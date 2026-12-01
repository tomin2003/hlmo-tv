# SPDX-License-Identifier: GPL-3.0-or-later
"""Physical press ownership, timed repeats and emergency escape."""
from dataclasses import dataclass

@dataclass
class Press:
    code: int
    since: float
    next_repeat: float
    escaped: bool = False
    capped: bool = False

class KeyState:
    REPEAT_DELAY = .50
    REPEAT_INTERVAL = 1 / 6
    MAX_HOLD = 4.0
    def __init__(self, back, repeatable, emit, home, hold=1.5):
        self.back, self.repeatable = back, repeatable
        self.emit, self.home, self.hold = emit, home, hold
        self.keys = {}

    def event(self, raw, code, value, now):
        if value == 1 and raw not in self.keys:
            self.keys[raw] = Press(code, now, now + self.REPEAT_DELAY)
            if code != self.back and sum(p.code==code for p in self.keys.values())==1:
                self.pulse(code)
        elif value == 0 and raw in self.keys:
            p = self.keys.pop(raw)
            if p.code == self.back:
                if not p.escaped:
                    if now-p.since >= self.hold:
                        self.home()
                    else:
                        self.emit(p.code, 1)
                        self.emit(p.code, 0)
    def pulse(self, code):
        self.emit(code, 1)
        self.emit(code, 0)

    def reconcile(self, active):
        # A lost release must never produce a synthetic Back or another press.
        missing=set(self.keys) - set(active)
        for raw in missing:
            self.keys.pop(raw)
        return len(missing)

    def tick(self, now):
        repeated=set()
        capped=0
        for p in self.keys.values():
            if p.code == self.back and not p.escaped and now-p.since >= self.hold:
                p.escaped = True
                self.home()
            elif p.code in self.repeatable and now-p.since >= self.MAX_HOLD:
                if not p.capped:
                    p.capped=True
                    capped+=1
            elif p.code in self.repeatable and now >= p.next_repeat:
                p.next_repeat = now + self.REPEAT_INTERVAL
                if p.code not in repeated:
                    repeated.add(p.code)
                    self.pulse(p.code)
        return capped

    def release(self):
        self.keys.clear()
