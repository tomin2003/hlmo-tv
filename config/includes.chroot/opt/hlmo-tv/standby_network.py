# SPDX-License-Identifier: GPL-3.0-or-later
"""Coordinate the software standby radio with package maintenance across processes."""
from contextlib import contextmanager
import fcntl
from pathlib import Path
import time

from network import nm
from storage import STATE

GUARD = Path('/run/hlmo-standby-radio.lock')
LEASE = Path('/run/hlmo-update-radio.lock')
WIFI = STATE/'standby-restore-wifi'


@contextmanager
def guard():
    with GUARD.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def leased():
    with LEASE.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def park(marker=WIFI, radio=nm):
    """Called under guard, only if Wi-Fi was enabled before standby."""
    marker.touch(mode=0o600)
    if not leased():
        radio('radio', 'wifi', 'off', timeout=4)


def restore(marker=WIFI, radio=nm):
    with guard():
        if marker.exists():
            radio('radio', 'wifi', 'on', timeout=4)
            marker.unlink()


def settle(marker=WIFI, radio=nm):
    """Recovery after a killed update service; do not interrupt another run."""
    with guard():
        if marker.exists() and not leased():
            radio('radio', 'wifi', 'off', timeout=4)


def wait_network(radio):
    # NetworkManager's network-online target is not re-run after radio changes.
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        states = radio('-t', '-f', 'TYPE,STATE', 'device', 'status', timeout=4)
        if any(x in states.splitlines() for x in ('wifi:connected', 'ethernet:connected')):
            return
        time.sleep(1)
    # APT is the authoritative test (e.g. wired/VPN access may still work).


@contextmanager
def maintenance(marker=None, radio=None):
    if marker is None:
        marker = WIFI
    if radio is None:
        radio = nm
    with LEASE.open('a') as lease:
        try:
            with guard():
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                parked = marker.exists()
                if parked:
                    radio('radio', 'wifi', 'on', timeout=4)
            if parked:
                wait_network(radio)
            yield
        finally:
            # Release the lease while holding guard so a concurrent standby
            # entry cannot miss the last opportunity to park the radio.
            with guard():
                fcntl.flock(lease, fcntl.LOCK_UN)
                if marker.exists() and not leased():
                    radio('radio', 'wifi', 'off', timeout=4)


if __name__ == '__main__':
    settle()
