# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep optional audio devices from taking down the launcher."""
import logging

log = logging.getLogger(__name__)


class AudioRecovery:
    def __init__(self, device):
        self.device = device
        self.last_headsets = ()
        self.errors = {}
        self.startup_pending = True

    def attempt(self, label, operation):
        # Audio services and peripherals can disappear mid-operation. Keep the
        # exception boundary here, not around the rest of the launcher loop.
        try:
            operation()
        except Exception as exc:
            fingerprint = (type(exc), str(exc))
            if self.errors.get(label) != fingerprint:
                log.warning('%s failed; keeping launcher running', label, exc_info=True)
            self.errors[label] = fingerprint
            return False
        self.errors.pop(label, None)
        return True

    def startup(self):
        def restore():
            self.device.configure_audio()
            prefs = self.device.read()
            if 'volume' in prefs and not prefs['fixed']:
                self.device.pactl('set-sink-volume', '@DEFAULT_SINK@',
                                  str(max(0, min(100, int(prefs['volume']))))+'%')
                self.device.pactl('set-sink-mute', '@DEFAULT_SINK@',
                                  str(int(bool(prefs.get('muted')))))
        self.startup_pending = not self.attempt('Audio startup', restore)
        return not self.startup_pending

    def poll(self):
        if self.startup_pending and not self.startup():
            return False
        def route():
            headsets = self.device.bluetooth_sinks()
            new = [name for name in headsets if name not in self.last_headsets]
            if new:
                self.device.configure_audio(new[-1])
            elif headsets != self.last_headsets:
                self.device.configure_audio()
            # Do not advance after failed routing; retry on the next poll.
            self.last_headsets = headsets
        return self.attempt('Bluetooth audio routing', route)

    def hdmi(self):
        return self.attempt('HDMI audio routing', self.device.configure_audio)
