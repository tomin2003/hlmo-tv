# SPDX-License-Identifier: GPL-3.0-or-later
import os,queue,re,signal,subprocess,threading,time
from pathlib import Path
from werkzeug.serving import make_server, WSGIRequestHandler
from inputs import input_worker
from input_devices import has_pointer
from power_overlay import overlay
from standby import restore_wifi
from mixer import mixer_state
from audio_recovery import AudioRecovery
import device,browser_user
from appearance import publish_input_theme

class ApplianceRequestHandler(WSGIRequestHandler):
    def log_request(self, code='-', size='-'):
        # Fast cached volume queries are routine; retain errors and other logs.
        if self.command=='GET' and self.path=='/api/settings/volume' and str(code)=='200':
            return
        super().log_request(code,size)

def run(app,commands,recovery,display_state,apps,user_agent):
    import diagnostics
    import pairing
    import settings
    from idle import idle
    stop = threading.Event()
    try:
        restore_wifi()
    except (RuntimeError, OSError, subprocess.TimeoutExpired):
        print('<4>Could not restore Wi-Fi after standby', flush=True)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    server = make_server("127.0.0.1", 8080, app, threaded=True, request_handler=ApplianceRequestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    input_thread = threading.Thread(target=input_worker, args=(stop,commands,mixer_state), daemon=True)
    input_thread.start()
    idle.busy = lambda: bool(display_state.preview or pairing.busy or settings.lock.locked()
                             or settings.volumes.lock.locked() or settings.updates.lock.locked())
    power_thread = threading.Thread(target=idle.run, args=(stop,), daemon=True)
    power_thread.start()
    HOME = "http://127.0.0.1:8080/"
    proc = None
    compositor=None
    serial=0
    active='Home'
    errors=queue.Queue(maxsize=16)
    zone=device.read().get('zone')
    if zone: os.environ['TZ']=zone;time.tzset()
    audio_recovery=AudioRecovery(device)
    audio_recovery.startup()
    def monitor_volume():
        while not stop.is_set():
            try:
                if not idle.standby:
                    mixer_state()
            except Exception as exc: print(f'<4>Volume monitor: {exc}',flush=True)
            stop.wait(2)
    threading.Thread(target=monitor_volume,daemon=True).start()
    try: device.set_ssh(device.read()['ssh'])
    except Exception as exc: print(f'SSH startup: {exc}',flush=True)
    env = {**os.environ,**browser_user.environment()}
    child_ids=browser_user.credentials()
    media = diagnostics.configure(env, child_ids)
    app.config['HLMO_MEDIA'] = media
    diagnostics.publish(media, device.read()['jellyfin'])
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
        overlay.close()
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
            painted = re.fullmatch(r'HLMO:painted:([0-9]{1,10})\n', line)
            if painted:
                if epoch == serial:
                    overlay.acknowledge(int(painted.group(1)))
                continue
            pointer = re.fullmatch(r'HLMO:power-pointer:([0-9]{1,10}):([0-3])\n', line)
            if pointer:
                if epoch == serial:
                    overlay.pointer_hit(int(pointer.group(1)), int(pointer.group(2)))
                continue
            if line in ('HLMO:media:0\n','HLMO:media:1\n'):
                if epoch == serial:
                    idle.heartbeat(line.strip().endswith('1'))
                continue
            # Keep diagnostic categories without recording pages or tokens.
            if re.search(r'(eglInitialize|gbm_create|drmModeSetCrtc|permission denied|failed to initialize)',line,re.I):
                print('Graphics initialization warning: check DRM connector, device access and driver.',flush=True)
            protocol=re.search(r'\b(xdg_popup|xdg_wm_base|xdg_surface|wl_display)(?:@\d+)?: error (\d+)',line,re.I)
            if protocol:
                print(f'<4>Cog Wayland protocol error: {protocol.group(1)} code {protocol.group(2)}',flush=True)
            elif re.search(r'(xdg_popup|xdg_wm_base|xdg_surface|wl_display).*?(error|invalid|failed)|wayland.*protocol error|protocol error.*wayland',line,re.I):
                print('<4>Cog Wayland protocol warning: popup or surface operation failed.',flush=True)
            match=re.search(r'> (Page load error|TLS Error|Crash!|Out of memory!): (.*)',line)
            if match:
                # The intentional radio outage must not replace the parked app with Home.
                if overlay.pending == 'standby' and match.group(1) == 'Page load error':
                    continue
                print(f'<4>Cog reported: {match.group(1)}',flush=True)
                try: errors.put_nowait((epoch,match.group(1),'Browser reported a navigation failure.'))
                except queue.Full: pass
    def start(url=HOME,output=None,mode=None):
        nonlocal proc,compositor
        close()
        config=device.read()
        publish_input_theme(config)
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
        browser_env=dict(env)
        browser_env.pop('HLMO_SOFTWARE_CURSOR',None)
        browser_env.pop('COG_PLATFORM_DRM_CURSOR',None)
        runtime_assets=Path('/opt/hlmo-tv/pointer-runtime')
        compat=runtime_assets/'pointer_compat.so'
        if compat.is_file():
            browser_env['LD_PRELOAD']=':'.join(filter(None,[str(compat),browser_env.get('LD_PRELOAD')]))
        if platform==['--platform=wl']:
            cursor_theme=runtime_assets/'cursor-theme'
            if (cursor_theme/'default/cursors/left_ptr').is_file():
                browser_env['XCURSOR_PATH']=str(cursor_theme)
                browser_env['HLMO_SOFTWARE_CURSOR']='1'
        elif has_pointer():
            # Cog 0.18.4 DRM gates pointer events on the hardware cursor.
            browser_env['COG_PLATFORM_DRM_CURSOR']='1'
        print('Starting Cog',platform,'output',output,'mode',mode,flush=True)
        proc = subprocess.Popen(["cog", *platform, "--web-extensions-dir=/opt/hlmo-tv/extensions", "--cookie-jar=sqlite:/var/lib/hlmo-tv/data/cookies.sqlite", "--user-agent=" + user_agent, "--bg-color=#111820ff", "--webprocess-failure=exit", url], **child_ids,env=browser_env, start_new_session=True,stderr=subprocess.PIPE,text=True,errors='replace')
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
        overlay.close()
        recovery.update(app=name,title=title,detail=detail,category=category)
        print(f'<4>Application recovery: {name}: {title}: {detail}',flush=True)
        url=HOME+'?recovery=1'
        if not cogctl('open',url) and not safe_start(url):
            if not safe_start(url,'auto','auto'): raise RuntimeError('Unable to restore launcher')
    def navigate(name):
        nonlocal active
        if name=='Power':
            overlay.toggle()
            return
        overlay.close()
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
        if name == 'Jellyfin':
            diagnostics.publish(media, url)
        publish_input_theme(device.read())
        active=name
        print(f"Navigating to {name}", flush=True)
        if not cogctl("open", url):
            show_error(name,'Could not open '+name,'Browser navigation failed.')
    try:
        if not safe_start():
            if not safe_start(HOME+'?settings=display','auto','auto'): raise RuntimeError("Cog failed to initialize")
            device.save(display='auto',mode='auto')
        last_hdmi=device.preferred_hdmi()
        next_probe=0
        while not stop.is_set():
            # Never leave a running launcher with a dead physical-input worker.
            if not input_thread.is_alive():
                raise RuntimeError("Physical input worker stopped; restarting launcher")
            overlay.poll(stop, lambda: input_thread.is_alive() and proc is not None and proc.poll() is None and
                         (compositor is None or compositor.poll() is None), proc, compositor)
            if time.monotonic()>=next_probe:
                next_probe=time.monotonic()+2
                audio_recovery.poll()
                hdmi=device.preferred_hdmi()
                with idle.lock:
                    idle.resumed(time.monotonic())
                if hdmi!=last_hdmi and not display_state.preview and time.monotonic() >= idle.hdmi_grace:
                    last_hdmi=hdmi
                    if device.read()['audio']=='auto':
                        audio_recovery.hdmi()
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
                print(f'<4>Launcher child stopped: Cog={proc.poll() if proc else None}, '
                      f'Weston={compositor.poll() if compositor else None}',flush=True)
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
        stop.set()
        idle.changed.set()
        power_thread.join(timeout=4)
        close()
        server.shutdown()
        server.server_close()

