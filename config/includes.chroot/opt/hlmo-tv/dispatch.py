# SPDX-License-Identifier: GPL-3.0-or-later
"""Appliance API adapter for the native synchronized transition queue."""
import ctypes as C
import errno
import math
import os
import queue
import weakref
import native_core as native

class Transitions:
    def __init__(self):
        self._queue = native.transitions_new()
        if not self._queue: raise MemoryError('Unable to allocate transition queue')
        self._finalize = weakref.finalize(self, native.transitions_free, self._queue)

    def put(self, name):
        if not isinstance(name, str) or '\0' in name:
            raise ValueError('Invalid transition name')
        error = native.transitions_put(self._queue, native.encode(name))
        if error == errno.ENOSPC: raise queue.Full
        if error: raise OSError(error, os.strerror(error))

    def get(self, timeout):
        if timeout is not None and (not math.isfinite(timeout) or timeout < 0):
            raise ValueError('Invalid timeout')
        millis = -1 if timeout is None else min(2147483647, math.ceil(timeout*1000))
        out = C.create_string_buffer(64)
        error = native.transitions_get(self._queue, out, len(out), millis)
        if error == errno.ETIMEDOUT: raise queue.Empty
        if error: raise OSError(error, os.strerror(error))
        return out.value.decode('utf-8')

    def finish(self, name):
        native.transitions_finish(self._queue, native.encode(name))
