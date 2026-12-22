# SPDX-License-Identifier: GPL-3.0-or-later
"""Standby for the launcher's own Weston or direct Cog DRM session."""
import ctypes as C
import os
from pathlib import Path
import re
import signal
import time

import wake

CONNECTOR = 0xc0c0c0c0  # DRM_MODE_OBJECT_CONNECTOR
ON, OFF = 0, 3


class Properties(C.Structure):
    _fields_ = [('count', C.c_uint32), ('ids', C.POINTER(C.c_uint32)),
                ('values', C.POINTER(C.c_uint64))]


class Property(C.Structure):
    # Only the public prefix of drmModePropertyRes is needed.
    _fields_ = [('id', C.c_uint32), ('flags', C.c_uint32), ('name', C.c_char * 32)]


def library():
    drm = C.CDLL('libdrm.so.2')
    drm.drmModeObjectGetProperties.argtypes = [C.c_int, C.c_uint32, C.c_uint32]
    drm.drmModeObjectGetProperties.restype = C.POINTER(Properties)
    drm.drmModeFreeObjectProperties.argtypes = [C.POINTER(Properties)]
    drm.drmModeGetProperty.restype = C.POINTER(Property)
    drm.drmModeFreeProperty.argtypes = [C.POINTER(Property)]
    drm.drmModeConnectorSetProperty.argtypes = [C.c_int, C.c_uint32, C.c_uint32, C.c_uint64]
    return drm


def active_dpms(drm, fd, connector):
    props = drm.drmModeObjectGetProperties(fd, connector, CONNECTOR)
    if not props:
        return None
    try:
        for i in range(props.contents.count):
            if props.contents.values[i] != ON:
                continue
            prop = drm.drmModeGetProperty(fd, props.contents.ids[i])
            if prop:
                try:
                    if prop.contents.name == b'DPMS':
                        return prop.contents.id
                finally:
                    drm.drmModeFreeProperty(prop)
    finally:
        drm.drmModeFreeObjectProperties(props)
    return None


def master(stack, drm, pid):
    # Opening cardN again loses DRM master. Duplicate only our direct child's
    # existing card handle, never take over a seat or change its permissions.
    duplicate = C.CDLL(None, use_errno=True).pidfd_getfd
    pidfd = os.pidfd_open(pid)
    try:
        for entry in Path(f'/proc/{pid}/fd').iterdir():
            try:
                target = os.readlink(entry)
            except OSError:
                continue
            if not re.fullmatch('/dev/dri/card[0-9]+', target):
                continue
            fd = duplicate(pidfd, int(entry.name), 0)
            if fd < 0:
                continue
            stack.callback(os.close, fd)
            if os.readlink(f'/proc/self/fd/{fd}') == target and drm.drmIsMaster(fd) == 1:
                return fd, Path(target).name
    finally:
        os.close(pidfd)
    raise OSError('No accessible DRM master')


def restore(owner, set_power, fd, connector, prop):
    for delay in (0, .1, .3):
        if delay:
            time.sleep(delay)
        if set_power(fd, connector, prop, ON) == 0:
            return
    # Force the normal child recovery path to modeset again on link failure.
    print('<4>DRM wake failed, restarting display session', flush=True)
    owner.terminate()


def resume(pid):
    try:
        os.killpg(pid, signal.SIGCONT)
    except ProcessLookupError:
        pass


def park(stack, browser, compositor):
    # Each child starts a separate session. Pause rendering only after the
    # black frame acknowledgement. The launcher, evdev and BlueZ stay live.
    owner = compositor or browser
    try:
        for child in (browser, compositor):
            if child is not None and child.poll() is None:
                os.killpg(child.pid, signal.SIGSTOP)
                stack.callback(resume, child.pid)
        if owner is None or owner.poll() is not None:
            return
        drm = library()
        fd, card = master(stack, drm, owner.pid)
        for port in wake.SYS.glob(f'class/drm/{card}-*'):
            connector = wake.read(port/'connector_id')
            if not connector.isdecimal() or wake.read(port/'enabled') != 'enabled':
                continue
            ident = int(connector)
            prop = active_dpms(drm, fd, ident)
            if prop is None:
                continue
            set_power = drm.drmModeConnectorSetProperty
            if set_power(fd, ident, prop, OFF) == 0:
                stack.callback(restore, owner, set_power, fd, ident, prop)
                print(f'Standby: disabled {port.name}', flush=True)
            else:
                print(f'<4>Cannot power down {port.name}', flush=True)
    except (OSError, AttributeError) as exc:
        print(f'<4>Using black standby frame: {exc}', flush=True)
