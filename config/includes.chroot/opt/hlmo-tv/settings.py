# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess, re, threading, time
from pathlib import Path
from flask import Blueprint, request, abort, current_app
import appearance, idle, wake
import device, storage, updates, volumes, first_boot
from appearance import preferences, THEMES, HINTS, SOUNDS
settings = Blueprint('settings', __name__)
lock = threading.Lock()

from commands import execute as run
from network import nm,network
from bluetooth import bt,bluetooth,set_power,discover
from time_settings import date
from mixer import audio_lock,audio_status,mixer_state
def network_details():
    return dict(ssh=optional_section(device.ssh_status),
                interfaces=[{'name':p.parent.name,'mac':p.read_text().strip()}
                            for p in sorted(Path('/sys/class/net').glob('*/address')) if p.parent.name!='lo'])

def power_status():
    return dict(idle.preferences(), timer=idle.idle.timer_status())

def system_status(include_network=True):
    logs=run('journalctl','-b','-u','hlmo-tv.service','-u','NetworkManager.service','-u','bluetooth.service','-p','warning','-n','16','-o','short-monotonic','--no-pager')
    result=dict(media=current_app.config.get('HLMO_MEDIA'),version=Path(__file__).with_name('VERSION').read_text().strip(),
                kernel=run('uname','-sr'),uptime=run('uptime','-p'),logs=[] if logs=='-- No entries --' else logs.splitlines())
    if include_network:
        result.update(network_details(),persistence=storage.status()['mode'])
    return result

def system_page_status():
    return dict(system_status(False),storage=optional_section(volumes.status))

@settings.before_request
def authorize():
    if request.host!='127.0.0.1:8080' or request.headers.get('X-HLMO-Token')!=current_app.config['HLMO_TOKEN']: abort(403)

@settings.errorhandler(RuntimeError)
@settings.errorhandler(subprocess.TimeoutExpired)
@settings.errorhandler(OSError)
def failure(e): return {'error':str(e) if not isinstance(e,subprocess.TimeoutExpired) else 'Operation timed out'}, 400

def optional_section(reader):
    # A peripheral status query should not make unrelated settings unusable.
    try:
        return reader()
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        return {'error': str(exc) or 'Status unavailable'}

@settings.get('/api/settings/<category>')
def status(category):
    if category=='network-page': return dict(network=optional_section(network), advanced=optional_section(network_details))
    if category=='accessories':
        import remote
        return dict(bluetooth=optional_section(bluetooth), remote=optional_section(remote.status))
    if category=='display-page': return dict(display=optional_section(lambda: status('display')), audio=optional_section(audio_status), appearance=preferences(device.read()))
    if category=='system-page': return dict(system=optional_section(system_page_status), power=optional_section(power_status))
    if category=='preferences': return dict(appearance=preferences(device.read()), time=optional_section(date), apps={'jellyfin':device.read()['jellyfin']})
    if category=='first-boot': return first_boot.status()
    if category=='appearance': return preferences(device.read())
    if category=='storage': return volumes.status()
    if category=='updates': return updates.status()
    if category=='update-log': return updates.recent_log()
    if category=='network': return network()
    if category=='bluetooth': return bluetooth()
    if category=='time': return date()
    if category=='system': return dict(system_status(), storage=optional_section(volumes.status))
    if category=='audio': return audio_status()
    if category=='volume':
        from volume_state import read
        return read()
    if category=='apps': return {'jellyfin':device.read()['jellyfin']}
    if category=='display':
        result = current_app.config['HLMO_DISPLAY']('status',{})
        if request.args.get('preview') == '1': return result
        return dict(result, **idle.preferences(), timer=idle.idle.timer_status(),
                    backlight=any(wake.SYS.glob('class/backlight/*/bl_power')))
    if category=='ssh': return device.ssh_status()
    if category=='remote':
        import remote
        return remote.status()
    if category=='indicators':
        from indicators import status as radio_status
        fmt=Path('/var/lib/hlmo-tv/time-format')
        clock_format=fmt.read_text().strip() if fmt.exists() else '24'
        return dict(radio_status(),timer=idle.idle.timer_status(),hint_source=appearance.hint_source,format=clock_format,clock=time.strftime('%H:%M' if clock_format=='24' else '%I:%M %p'))
    abort(404)

@settings.post('/api/settings/<category>/<action>')
def change(category,action):
    d=request.get_json(silent=True) or {}
    if not isinstance(d,dict): abort(400)
    def val(k):
        v=d.get(k)
        if not isinstance(v,str) or not v or '\0' in v or len(v)>256: abort(400)
        return v
    if category=='first-boot':
        with lock:
            if action=='start':return first_boot.start()
            if action=='stop':return first_boot.stop()
            if action=='complete' and d.get('confirmed') is True:return first_boot.complete()
        abort(400)
    if category=='appearance':
        options = {'theme': THEMES, 'hints': HINTS, 'sounds': SOUNDS}
        if action not in options or d.get('value') not in options[action]: abort(400)
        return preferences(device.save(**{action:d['value']}))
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
        if action=='toggle': return device.set_ssh(d.get('on') is True)
        if action=='password':
            device.password_login(d.get('on') is True,d.get('password'))
            return device.ssh_status()
        abort(404)
    if category in ('display','power-settings') and action=='idle':
        key, value = val('key'), d.get('value')
        if key == 'sleep_timer' and type(value) is int and value in idle.SLEEP_TIMES:
            idle.idle.set_timer(value)
        elif key in idle.OPTIONS and type(value) is type(idle.DEFAULTS[key]) and value in idle.OPTIONS[key]:
            device.save(**{key:value})
        else:
            abort(400)
        idle.idle.activity()
        return power_status() if category=='power-settings' else status('display')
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
        return status('system')
    if category=='system' and action=='ssh':
        device.set_ssh(d.get('on') is True)
        return status('system')
    if category=='power':
        if action == 'menu':
            current_app.config['HLMO_COMMANDS'].put('Power')
            return {'ok':True}
        if action not in ('poweroff','reboot'): abort(404)
        if d.get('confirmed') is not True: abort(400)
        run('systemctl','--no-block',action,timeout=5)
        return {'ok':True}
    # A pending agent request must not wait behind network activation.
    if category=='bluetooth' and action=='reply':
        from pairing import reply
        reply(d)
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
            if first_boot.active() or pairing_status()['busy']:
                raise RuntimeError('Pairing in progress. Wait for it to finish before changing Bluetooth settings.')
            if action=='radio': set_power(d.get('on') is True)
            elif action=='scan': discover()
            elif action in ('pair','connect','disconnect','remove'):
                mac=val('mac')
                if not re.fullmatch(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}',mac): abort(400)
                if action=='pair':
                    from pairing import pair
                    return {'attempt':pair(mac)}
                else: bt(action,mac,timeout=30)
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
