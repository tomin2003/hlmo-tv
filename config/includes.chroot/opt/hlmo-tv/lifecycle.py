# SPDX-License-Identifier: GPL-3.0-or-later
import os,queue,re,signal,subprocess,threading,time
from pathlib import Path
from werkzeug.serving import make_server, WSGIRequestHandler
from inputs import input_worker
from mixer import mixer_state
import device,browser_user

class ApplianceRequestHandler(WSGIRequestHandler):
    def log_request(self, code='-', size='-'):
        # Fast cached volume queries are routine; retain errors and other logs.
        if self.command=='GET' and self.path=='/api/settings/volume' and str(code)=='200':
            return
        super().log_request(code,size)

def run(app,commands,recovery,display_state,apps,user_agent):
    from diagnostics import graphics
    graphics()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    server = make_server("127.0.0.1", 8080, app, threaded=True, request_handler=ApplianceRequestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=input_worker, args=(stop,commands,mixer_state), daemon=True).start()
    HOME = "http://127.0.0.1:8080/"
    proc = None
    compositor=None
    serial=0
    active='Home'
    errors=queue.Queue(maxsize=16)
    zone=device.read().get('zone')
    if zone: os.environ['TZ']=zone;time.tzset()
    try:
        device.configure_audio()
        prefs=device.read()
        if 'volume' in prefs and not prefs['fixed']:
            device.pactl('set-sink-volume','@DEFAULT_SINK@',str(max(0,min(100,int(prefs['volume']))))+'%')
            device.pactl('set-sink-mute','@DEFAULT_SINK@',str(int(bool(prefs.get('muted')))))
    except (RuntimeError,OSError) as exc: print(f'<4>Audio startup: {exc}',flush=True)
    def monitor_volume():
        while not stop.is_set():
            try: mixer_state()
            except Exception as exc: print(f'<4>Volume monitor: {exc}',flush=True)
            stop.wait(2)
    threading.Thread(target=monitor_volume,daemon=True).start()
    try: device.set_ssh(device.read()['ssh'])
    except Exception as exc: print(f'SSH startup: {exc}',flush=True)
    env = {**os.environ,**browser_user.environment()}
    child_ids=browser_user.credentials()
    env["GST_PLUGIN_FEATURE_RANK"] = "hlsdemux2:0,hlsdemux:300"
    env["GST_DEBUG"] = "1"
    state = Path("/var/lib/hlmo-tv")
    for key, sub in [("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"), ("XDG_CONFIG_HOME", "config")]:
        directory = state / sub
        directory.mkdir(parents=True, exist_ok=True)
        env[key] = str(directory)
    def terminate(child):
        if child is not None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:pass
                child.wait(timeout=3)
    def close():
        nonlocal proc,compositor,serial
        serial+=1
        terminate(proc);proc=None
        terminate(compositor);compositor=None
    def cogctl(*args):
        try:
            result = subprocess.run(["cogctl", *args], **child_ids, env=env, capture_output=True, text=True, timeout=5)
            if result.returncode != 0:
                print("Cog control request failed",flush=True)
            return result.returncode == 0
        except (subprocess.TimeoutExpired, OSError) as exc:
            print('Cog control request timed out or failed', flush=True)
            return False
    def read_browser(child,epoch):
        for line in child.stderr:
            # Keep diagnostic categories without recording pages or tokens.
            if re.search(r'(eglInitialize|gbm_create|drmModeSetCrtc|permission denied|failed to initialize)',line,re.I):
                print('Graphics initialization warning: check DRM connector, device access and driver.',flush=True)
            match=re.search(r'> (Page load error|TLS Error|Crash!|Out of memory!): (.*)',line)
            if match:
                try: errors.put_nowait((epoch,match.group(1),'Browser reported a navigation failure.'))
                except queue.Full: pass
    def start(url=HOME,output=None,mode=None):
        nonlocal proc,compositor
        close()
        config=device.read()
        if output is None and config['display']=='auto': output=device.preferred_hdmi()
        output=output if output is not None else config['display']
        mode=mode if mode is not None else config['mode']
        env.pop('ALSA_CONFIG_PATH',None)
        if 'ALSA_CONFIG_PATH' in os.environ: env['ALSA_CONFIG_PATH']=os.environ['ALSA_CONFIG_PATH']
        env.pop('COG_PLATFORM_DRM_VIDEO_MODE',None)
        env.pop('WAYLAND_DISPLAY',None)
        platform=['--platform=drm','--platform-params=renderer=gles']
        if output!='auto':
            try: device.validate_display(output,mode)
            except RuntimeError: return False
            runtime=Path('/run/hlmo-browser')
            env['XDG_RUNTIME_DIR']=str(runtime)
            env['WAYLAND_DISPLAY']='hlmo-wayland'
            env['COG_PLATFORM_WL_VIEW_FULLSCREEN']='1'
            device.execute('systemctl','start','seatd.service',timeout=5)
            env['LIBSEAT_BACKEND']='seatd'
            selected=next(d for d in device.displays() if d['id']==output)
            ini=Path('/run/hlmo-weston.ini')
            config_text='[core]\nidle-time=0\n[keyboard]\nrepeat-delay=500\nrepeat-rate=6\n'
            for d in device.displays():
                if d['id'].split('-',1)[0]!=output.split('-',1)[0]: continue
                config_text+='\n[output]\nname='+d['name']+'\nmode='+('preferred' if mode=='auto' and d['id']==output else mode if d['id']==output else 'off')+'\n'
            ini.write_text(config_text)
            ini.chmod(0o644)
            socket=runtime/'hlmo-wayland'
            try: socket.unlink(missing_ok=True)
            except OSError: return False
            compositor=subprocess.Popen(['weston','--backend=drm','--shell=kiosk-shell.so','--socket=hlmo-wayland','--config='+str(ini),'--drm-device='+output.split('-',1)[0],'--continue-without-input'],**child_ids,env=env,start_new_session=True)
            for _ in range(40):
                if compositor.poll() is not None: return False
                if socket.exists(): break
                stop.wait(.15)
            else: return False
            platform=['--platform=wl']
        elif mode!='auto':
            try: device.validate_display(output,mode)
            except RuntimeError: return False
            env['COG_PLATFORM_DRM_VIDEO_MODE']=mode
        print('Starting Cog',platform,'output',output,'mode',mode,flush=True)
        proc = subprocess.Popen(["cog", *platform, "--web-extensions-dir=/opt/hlmo-tv/extensions", "--cookie-jar=sqlite:/var/lib/hlmo-tv/data/cookies.sqlite", "--user-agent=" + user_agent, "--bg-color=#111820ff", "--webprocess-failure=exit", url], **child_ids,env=env, start_new_session=True,stderr=subprocess.PIPE,text=True,errors='replace')
        threading.Thread(target=read_browser,args=(proc,serial),daemon=True).start()
        stop.wait(2)
        return proc.poll() is None
    def safe_start(url=HOME,output=None,mode=None):
        try: return start(url,output,mode)
        except (OSError,RuntimeError,StopIteration) as exc:
            print(f'Display startup: {exc}',flush=True);return False
    def show_error(name,title,detail,category='network'):
        nonlocal active
        active='Home'
        recovery.update(app=name,title=title,detail=detail,category=category)
        print(f'<4>Application recovery: {name}: {title}: {detail}',flush=True)
        url=HOME+'?recovery=1'
        if not cogctl('open',url) and not safe_start(url):
            if not safe_start(url,'auto','auto'): raise RuntimeError('Unable to restore launcher')
    def navigate(name):
        nonlocal active
        if name=='Power':
            active='Home'
            if not cogctl('open',HOME+'?power=1'): safe_start(HOME+'?power=1')
            return
        if name=='Home':
            active='Home';recovery.clear()
            if not cogctl('open',HOME): safe_start()
            return
        if name=='Jellyfin' and not device.read()['jellyfin']:
            show_error(name,'Set up Jellyfin','Enter your server address in Applications.','apps');return
        url=device.read()['jellyfin'] if name=='Jellyfin' else apps[name]['url']
        try: device.check_url(url,user_agent)
        except RuntimeError as exc:
            detail=str(exc)
            no_network=any(msg in detail.lower() for msg in ('network is unreachable','no route to host','network is down'))
            try:
                states=device.execute('nmcli','-t','-f','TYPE,STATE','device','status',timeout=3)
                no_network=no_network or not any(l in ('wifi:connected','ethernet:connected') for l in states.splitlines())
            except Exception: pass
            show_error(name,'No network connection' if no_network else 'Cannot connect to '+name,detail,'network' if no_network else 'apps' if name=='Jellyfin' else 'network');return
        active=name
        print(f"Navigating to {name}", flush=True)
        if not cogctl("open", url):
            show_error(name,'Could not open '+name,'Browser navigation failed.')
    try:
        if not safe_start():
            if not safe_start(HOME+'?settings=display','auto','auto'): raise RuntimeError("Cog failed to initialize")
            device.save(display='auto',mode='auto')
        last_hdmi=device.preferred_hdmi()
        last_headsets=()
        next_probe=0
        while not stop.is_set():
            if time.monotonic()>=next_probe:
                next_probe=time.monotonic()+2
                try:
                    headsets=device.bluetooth_sinks()
                    new=[name for name in headsets if name not in last_headsets]
                    if new: device.configure_audio(new[-1])
                    elif headsets!=last_headsets: device.configure_audio()
                    last_headsets=headsets
                except (RuntimeError,OSError,subprocess.TimeoutExpired) as exc:
                    print(f'Audio routing: {exc}',flush=True)
                hdmi=device.preferred_hdmi()
                if hdmi!=last_hdmi and not display_state.preview:
                    last_hdmi=hdmi
                    if device.read()['audio']=='auto':
                        try:
                            device.configure_audio()
                        except RuntimeError as exc: print(f'<4>HDMI audio: {exc}',flush=True)
                    if device.read()['display']=='auto':
                        if not safe_start() and not safe_start(HOME,'auto','auto'): raise RuntimeError('HDMI display change failed')
                        active='Home'
            with display_state.lock:
                expired=display_state.preview and display_state.preview['deadline'] and time.monotonic()>=display_state.preview['deadline']
                if expired: display_state.preview=None
            if expired:
                if not safe_start(HOME+'?settings=display') and not safe_start(HOME,'auto','auto'): raise RuntimeError('Display rollback failed')
                active='Home'
                continue
            if proc is None or proc.poll() is not None or compositor is not None and compositor.poll() is not None:
                with display_state.lock:
                    was_preview=display_state.preview is not None
                    display_state.preview=None
                if was_preview:
                    if not safe_start(HOME+'?settings=display') and not safe_start(HOME,'auto','auto'): raise RuntimeError('Display rollback failed')
                    active='Home';continue
                failed=active
                recovery.update(app=failed,title='Application stopped',detail='The browser stopped unexpectedly. You can retry or return home.',category='network')
                if not safe_start(HOME+'?recovery=1') and not safe_start(HOME+'?recovery=1','auto','auto'):
                    raise RuntimeError("Cog recovery failed")
                active='Home';continue
            try:
                epoch,title,detail=errors.get_nowait()
                if epoch==serial and active!='Home':
                    stop.wait(.3)
                    no_network=any(msg in detail.lower() for msg in ('network is unreachable','no route to host','network is down'))
                    show_error(active,'No network connection' if no_network else 'Connection interrupted' if title=='Page load error' else title,detail,'network')
            except queue.Empty: pass
            try:
                name = commands.get(timeout=0.25)
            except queue.Empty:
                continue
            if name=='EscapeHome':
                if not safe_start(): raise RuntimeError('Emergency browser restart failed')
                active='Home'
            elif name=='Display':
                with display_state.lock: attempt=dict(display_state.preview) if display_state.preview else None
                if attempt:
                    ok=safe_start(HOME+'?settings=display',attempt['output'],attempt['mode'])
                    with display_state.lock:
                        if display_state.preview and ok: display_state.preview['deadline']=time.monotonic()+20
                        else: display_state.preview=None
                    if not ok:
                        if not safe_start(HOME+'?settings=display') and not safe_start(HOME,'auto','auto'): raise RuntimeError('Display rollback failed')
                elif not safe_start(HOME+'?settings=display') and not safe_start(HOME,'auto','auto'): raise RuntimeError('Display rollback failed')
                active='Home'
            elif name=='Restart':
                if not safe_start(HOME+'?settings=audio') and not safe_start(HOME,'auto','auto'): raise RuntimeError('Browser restart failed')
                active='Home'
            else: navigate(name)
            commands.finish(name)
    finally:
        close()
        server.shutdown()
        server.server_close()

