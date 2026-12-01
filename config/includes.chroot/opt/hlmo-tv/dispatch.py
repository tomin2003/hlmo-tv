# SPDX-License-Identifier: GPL-3.0-or-later
import queue
import threading

class Transitions:
    def __init__(self):
        self.queue = queue.Queue()
        self.pending = set()
        self.lock = threading.Lock()

    def put(self, name):
        with self.lock:
            if name not in self.pending:
                self.pending.add(name)
                self.queue.put_nowait(name)

    def get(self, timeout):
        return self.queue.get(timeout=timeout)

    def finish(self, name):
        with self.lock:
            self.pending.discard(name)
