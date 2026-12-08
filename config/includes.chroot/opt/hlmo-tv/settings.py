# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess, re, threading, time
from pathlib import Path
from flask import Blueprint, request, abort, current_app
import device, power, storage, updates, volumes
settings = Blueprint('settings', __name__)
lock = threading.Lock()

from commands import execute as run
from network import nm,rows,network
from bluetooth import bt,bluetooth,set_power,discover
from time_settings import date
from mixer import audio_lock,audio_status,mixer_state
def system_status():
    logs=run('journalctl','-b','-u','hlmo-tv.service','-u','NetworkManager.service','-u','bluetooth.service','-p','warning','-n','16','-o','short-monotonic','--no-pager')
    return dict(media=current_app.config.get('HLMO_MEDIA'),version=Path(__file__).with_name('VERSION').read_text().strip(),ssh=device.ssh_status(),interfaces=[{'name':p.parent.name,'mac':p.read_text().strip()} for p in sorted(Path('/sys/class/net').glob('*/address')) if p.parent.name!='lo'],kernel=run('uname','-sr'),uptime=run('uptime','-p'),persistence=storage.status()['mode'],logs=[] if logs=='-- No entries --' else logs.splitlines())

@settings.before_request
def authorize():
    if request.host!='127.0.0.1:8080' or request.headers.get('X-HLMO-Token')!=current_app.config['HLMO_TOKEN']: abort(403)

@settings.errorhandler(RuntimeError)
@settings.errorhandler(subprocess.TimeoutExpired)
@settings.errorhandler(OSError)
def failure(e): return {'error':str(e) if not isinstance(e,subprocess.TimeoutExpired) else 'Operation timed out'}, 400

@settings.get('/api/settings/<category>')
def status(category):
    if category=='storage': return volumes.status()
    if category=='updates': return updates.status()
    if category=='network': return network()
    if category=='bluetooth': return bluetooth()
    if category=='power': return power.status()
    if category=='time': return date()
    if category=='system': return system_status()
    if category=='audio': return audio_status()
    if category=='volume':
        from volume_state import read
        return read()
    if category=='apps': return {'jellyfin':device.read()['jellyfin']}
    if category=='display': return current_app.config['HLMO_DISPLAY']('status',{})
    if category=='ssh': return device.ssh_status()
    if category=='remote':
        import remote
        return remote.status()
    if category=='indicators':
        ds=rows('-f','TYPE,STATE','device','status')
        try: powered='Powered: yes' in bt('show',timeout=3)
        except (RuntimeError,OSError,subprocess.TimeoutExpired): powered=False
        fmt=Path('/var/lib/hlmo-tv/time-format')
        return dict(wifi=any(r==['wifi','connected'] for r in ds),ethernet=any(r==['ethernet','connected'] for r in ds),bluetooth=powered,format=fmt.read_text().strip() if fmt.exists() else '24',clock=time.strftime('%H:%M' if not fmt.exists() or fmt.read_text().strip()=='24' else '%I:%M %p'))
    abort(404)

@settings.post('/api/settings/<category>/<action>')
def change(category,action):
    d=request.get_json(silent=True) or {}
    if not isinstance(d,dict): abort(400)
    sleep = current_app.config['HLMO_SLEEP']
    sleep.activity()
    def val(k):
        v=d.get(k)
        if not isinstance(v,str) or not v or '\0' in v or len(v)>256: abort(400)
        return v
    if category=='storage':
        if d.get('confirmed') is not True: abort(400)
        if action=='initialize':return volumes.initialize(val('identity'))
        if action=='reset':return volumes.request_reset(val('kind'),val('identity'))
        abort(404)
    if category=='updates':
        if action=='start' and d.get('confirmed') is True:return updates.start()
        if action=='schedule':return updates.schedule(val('time'),d.get('date'))
        if action=='automatic' and type(d.get('on')) is bool:
            updates.require_writable()
            with updates.lock:
                updates.systemctl('enable' if d['on'] else 'disable','--now',updates.TIMER)
            return updates.status()
        abort(400)
    if category=='audio':
        global audio_target
        if action=='fixed':
            device.save(fixed=d.get('on') is True)
            return audio_status()
        if action=='output':
            output=val('output')
            if output not in [o['id'] for o in device.audio_outputs()]: abort(400)
            with audio_lock:
                device.configure_audio(output);device.save(audio=output);audio_target=None
            device.chime()
            return audio_status()
        if action not in ('up','down','mute'): abort(404)
        result=audio_status(action)
        if not result['available']: raise RuntimeError('No adjustable ALSA playback mixer available')
        return result
    if category=='apps':
        if action=='save': return {'jellyfin':device.save(jellyfin=device.jellyfin_url(val('url')))['jellyfin']}
        if action=='test': return {'jellyfin':device.read()['jellyfin'],'result':device.check_url(device.read()['jellyfin'])}
        abort(404)
    if category=='ssh':
        if action!='toggle': abort(404)
        return device.set_ssh(d.get('on') is True)
    if category=='display':
        return current_app.config['HLMO_DISPLAY'](action,d)
    if category=='remote':
        import remote
        if action=='save': return remote.commit(d.get('replace') is True)
        if action=='reset': return remote.reset(val('action'))
        if action=='hold':
            ms=d.get('ms')
            if type(ms)!=int or not 750<=ms<=4000:abort(400)
            device.save(back_hold_ms=ms)
            return remote.status()
        if action=='learn': return remote.learn(val('device'),val('action'))
        if action=='clear': return remote.clear()
        if action=='cancel': return remote.cancel()
        abort(404)
    if category=='system' and action=='password':
        device.password_login(d.get('on') is True,d.get('password'))
        return system_status()
    if category=='system' and action=='ssh':
        device.set_ssh(d.get('on') is True)
        return system_status()
    if category=='power':
        if action=='timer':
            minutes=d.get('minutes')
            if type(minutes) is not int or minutes not in power.SLEEP_MINUTES: abort(400)
            device.save(sleep_minutes=minutes)
            return power.status()
        if action=='wake':
            from bluetooth import set_wake
            from pairing import status as pairing_status
            if type(d.get('on')) is not bool: abort(400)
            with lock:
                if pairing_status()['busy']:
                    raise RuntimeError('Wait for Bluetooth pairing to finish before changing wake settings.')
                set_wake(val('device'),d['on'])
            return power.status()
        if action not in ('poweroff','suspend','reboot'): abort(404)
        if d.get('confirmed') is not True: abort(400)
        if action=='suspend':
            sleep.suspend(require_wake=d.get('require_wake') is True)
        else:
            run('systemctl','--no-block',action,timeout=5)
        return {'ok':True}
    with lock:
        if category=='network':
            if action=='radio': nm('radio','wifi','on' if d.get('on') is True else 'off')
            elif action=='scan': nm('device','wifi','rescan'); time.sleep(2)
            elif action in ('connect','hidden'):
                from wifi import connect
                info=network()
                iface=next((x['device'] for x in info['devices'] if x['type']=='wifi'),None)
                if not iface: raise RuntimeError('No wireless interface')
                password=d.get('password','')
                if not isinstance(password,str) or len(password)>128 or '\0' in password:abort(400)
                if action=='connect':
                    ap=next((x for x in info['networks'] if x['bssid']==val('bssid')),None)
                    if not ap:raise RuntimeError('Access point changed. Scan again.')
                    ssid,security,bssid=ap['ssid'],ap['security'],ap['bssid']
                else:
                    ssid,security,bssid=val('ssid'),val('security'),None
                    if len(ssid.encode())>32 or security not in ('--','WPA2','WPA3'):abort(400)
                try: connect(ssid,password,security,iface,bssid,action=='hidden')
                except RuntimeError:raise
                except Exception:raise RuntimeError('Wi-Fi activation failed. Check signal, security and password.') from None
            elif action in ('forget','activate'):
                uuid=val('uuid')
                if uuid not in [x['uuid'] for x in network()['saved']]: abort(400)
                nm('connection','delete' if action=='forget' else 'up','uuid',uuid,timeout=40)
            elif action=='disconnect':
                dev=val('device')
                if dev not in [x['device'] for x in network()['devices'] if x['type']=='wifi']: abort(400)
                nm('device','disconnect',dev)
            else: abort(404)
            return network()
        if category=='bluetooth':
            from pairing import status as pairing_status
            if action!='reply' and pairing_status()['busy']:
                raise RuntimeError('Pairing in progress. Wait for it to finish before changing Bluetooth settings.')
            if action=='radio': set_power(d.get('on') is True)
            elif action=='scan': discover()
            elif action in ('pair','connect','disconnect','remove'):
                mac=val('mac')
                if not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',mac): abort(400)
                if action=='pair':
                    from pairing import pair
                    # Return the current device list before the agent begins
                    # waiting for a PIN/confirmation; allow replies promptly.
                    snapshot=bluetooth()
                    pair(mac)
                    return snapshot
                else: bt(action,mac,timeout=30)
            elif action=='reply':
                from pairing import reply
                reply(d)
                return {'ok':True}
            else: abort(404)
            return bluetooth()
        if category=='time':
            if action=='zone':
                zone=val('zone')
                if zone not in run('timedatectl','list-timezones').splitlines(): abort(400)
                try: run('timedatectl','set-timezone',zone)
                except RuntimeError:
                    local=Path('/etc/localtime.hlmo-new')
                    local.unlink(missing_ok=True);local.symlink_to(Path('/usr/share/zoneinfo')/zone)
                    local.replace('/etc/localtime')
                device.save(zone=zone)
                __import__('os').environ['TZ']=zone
                time.tzset()
            elif action=='ntp': run('timedatectl','set-ntp','true' if d.get('on') is True else 'false')
            elif action=='format':
                fmt=val('format')
                if fmt not in ('12','24'): abort(400)
                Path('/var/lib/hlmo-tv').mkdir(parents=True,exist_ok=True); Path('/var/lib/hlmo-tv/time-format').write_text(fmt)
            else: abort(404)
            return date()
        abort(404)

@settings.get('/api/settings/pairing')
def pairing_status():
    from pairing import status
    return status()
