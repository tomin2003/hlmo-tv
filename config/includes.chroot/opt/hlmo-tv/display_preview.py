# SPDX-License-Identifier: GPL-3.0-or-later
import threading,time
from flask import abort
import device

class Preview:
    def __init__(self,commands):
        self.commands=commands
        self.lock=threading.Lock()
        self.preview=None

    def control(self,action,d):
        with self.lock:
            state=device.read()
            if action=='preview':
                output,mode=d.get('output'),d.get('mode')
                if not isinstance(output,str) or not isinstance(mode,str): abort(400)
                if self.preview: raise RuntimeError('A display change is already pending')
                device.validate_display(output,mode)
                self.preview={'output':output,'mode':mode,'deadline':None}
                self.commands.put('Display')
            elif action=='confirm':
                if not self.preview or not self.preview['deadline'] or time.monotonic()>=self.preview['deadline']:
                    raise RuntimeError('Display confirmation expired')
                state=device.save(display=self.preview['output'],mode=self.preview['mode']);self.preview=None
            elif action=='revert':
                if self.preview: self.preview=None;self.commands.put('Display')
            elif action!='status': abort(404)
            return {'selected':state['display'],'mode':state['mode'],'outputs':device.displays(),'rates':device.rates_for(state['display']),
                    'preview':dict(self.preview) if self.preview else None,
                    'remaining':max(0,int(self.preview['deadline']-time.monotonic())) if self.preview and self.preview['deadline'] else 0}
