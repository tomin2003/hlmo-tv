# SPDX-License-Identifier: GPL-3.0-or-later
"""Evdev adapter for the native physical-press state machine."""
import ctypes as C
import weakref
import native_core as native

class KeyState:
    def __init__(self, back, repeatable, emit, home, hold=1.5):
        repeated = (C.c_int * len(repeatable))(*repeatable)
        self._state = native.keys_new(back, repeated, len(repeated))
        if not self._state:
            raise RuntimeError('Could not allocate input state')
        self._finalize = weakref.finalize(self, native.keys_free, self._state)
        self.emit, self.home, self.hold = emit, home, hold

    @property
    def keys(self):
        raw = (C.c_int * 768)()
        count = native.keys_active(self._state, raw, len(raw))
        return set(raw[:count])

    def _invoke(self, fn, *args):
        # ctypes callbacks cannot propagate exceptions across C; hand them back
        # to the caller after C finishes, instead of silently swallowing errors.
        errors = []
        def emit(code, value):
            if not errors:
                try: self.emit(code, value)
                except BaseException as exc: errors.append(exc)
        def home():
            if not errors:
                try: self.home()
                except BaseException as exc: errors.append(exc)
        result = fn(self._state, *args, self.hold, native.EMIT(emit), native.HOME(home))
        if errors: raise errors[0]
        return result

    def event(self, raw, code, value, now):
        self._invoke(native.keys_event, raw, code, value, now)

    def reconcile(self, active):
        values = tuple(active)
        raw = (C.c_int * len(values))(*values)
        return native.keys_reconcile(self._state, raw, len(raw))

    def tick(self, now):
        return self._invoke(native.keys_tick, now)

    def release(self):
        native.keys_release(self._state)
