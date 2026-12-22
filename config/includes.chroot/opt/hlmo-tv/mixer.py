# SPDX-License-Identifier: GPL-3.0-or-later
import threading,re
import device
import volume_state
audio_lock=threading.Lock()
audio_target=None

def mixer_state(action=None):
    with audio_lock:
        config=device.read()
        fixed=config['fixed']
        try:
            level=int(re.search(r'(\d+)%',device.pactl('get-sink-volume','@DEFAULT_SINK@')).group(1))
            muted='yes' in device.pactl('get-sink-mute','@DEFAULT_SINK@')
            if fixed:
                if level!=100: device.pactl('set-sink-volume','@DEFAULT_SINK@','100%')
                if muted: device.pactl('set-sink-mute','@DEFAULT_SINK@','0')
                level,muted=100,False
            elif action=='mute':
                muted=not muted
                device.pactl('set-sink-mute','@DEFAULT_SINK@',str(int(muted)))
            elif action in ('up','down'):
                level=max(0,min(100,level+(5 if action=='up' else -5)))
                device.pactl('set-sink-volume','@DEFAULT_SINK@',str(level)+'%')
            result=dict(available=True,level=level,muted=muted,fixed=fixed,control='Playback output')
            volume_state.publish(result, bool(action), theme=config.get('theme'))
            if action and not fixed:device.save(volume=level,muted=muted)
            return result
        except (RuntimeError,OSError,AttributeError):
            if action: raise
            result=dict(available=False,level=None,muted=False,fixed=fixed)
            volume_state.publish(result)
            return result

def audio_status(action=None):
    return {**mixer_state(action),'fixed':device.read()['fixed'],'selected':device.read()['audio'],'outputs':device.audio_outputs()}

