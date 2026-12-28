# SPDX-License-Identifier: GPL-3.0-or-later
"""Supervise a single, disposable BlueZ agent outside the launcher."""
import json
import logging
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import threading
import time

lock = threading.Lock()
busy = False
pending = None
error = ''
channel = None
attempt = None
deadline_seconds = 110
helper = Path(__file__).with_name('pair_agent.py')


def status():
    with lock:
        return dict(busy=busy, prompt=pending, error=error, attempt=attempt)


def reply(data):
    global pending
    with lock:
        if not busy or data.get('attempt') != attempt or channel is None:
            return
        if data.get('cancel') is True:
            message = {'cancel': True}
        elif pending and data.get('id') == pending['id'] and pending['kind'] != 'display':
            message = dict(id=pending['id'], accept=data.get('accept') is True,
                           value=str(data.get('value', ''))[:16])
        else:
            return
        channel.send(json.dumps(message).encode())
        pending = None


def pair(mac, automatic=False):
    global busy, error, attempt, channel
    with lock:
        if busy:
            raise RuntimeError('Pairing already in progress')
        parent, child = socket.socketpair(type=socket.SOCK_DGRAM)
        parent.setblocking(False)
        channel = parent
        attempt = secrets.token_hex(12)
        busy, error = True, ''
        try:
            threading.Thread(target=worker, args=(mac, parent, child, automatic), daemon=True).start()
        except Exception:
            parent.close()
            child.close()
            busy, channel = False, None
            raise
        return attempt


def worker(mac, parent, child, automatic=False):
    global busy, pending, error, channel
    result = 'Bluetooth pairing agent stopped. Try again.'
    try:
        with subprocess.Popen([sys.executable, str(helper), mac, str(child.fileno())] + (['automatic'] if automatic else []),
                              pass_fds=(child.fileno(),)) as proc:
            child.close()
            try:
                deadline = time.monotonic() + deadline_seconds
                while time.monotonic() < deadline:
                    if select.select([parent], [], [], .2)[0]:
                        msg = json.loads(parent.recv(4096))
                        if 'result' in msg:
                            result = msg['result']
                            break
                        with lock:
                            pending = msg['prompt']
                    elif proc.poll() is not None and not select.select([parent], [], [], 0)[0]:
                        logging.warning('Bluetooth pairing agent exited with status %s', proc.returncode)
                        break
                else:
                    result = 'Bluetooth pairing agent timed out. Try again.'
            finally:
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.kill()
    except Exception:
        logging.exception('Bluetooth pairing agent failed')
    finally:
        with lock:
            parent.close()
            child.close()
            busy, pending, channel, error = False, None, None, result

