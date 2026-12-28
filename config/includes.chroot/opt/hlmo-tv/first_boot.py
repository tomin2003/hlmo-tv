# SPDX-License-Identifier: GPL-3.0-or-later
"""One-shot setup marker created only by the installer or factory reset."""
import storage
import pairing


def pending():
    return (storage.STATE/'first-boot-pending').is_file()


def complete():
    with pairing.lock:
        if pairing.busy:
            raise RuntimeError('Finish or cancel Bluetooth pairing first.')
        (storage.STATE/'first-boot-pending').unlink(missing_ok=True)
    return {'pending': False}
