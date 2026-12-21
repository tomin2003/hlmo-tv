# SPDX-License-Identifier: GPL-3.0-or-later
"""Typed, minimal ctypes bridge to the native implementation.

There is deliberately no Python fallback: a mismatched or missing library is a
build error. Every borrowed buffer lives until its synchronous C call returns.
"""
import ctypes as C
import os
from pathlib import Path

LIBRARY = Path(__file__).with_name('native') / 'build' / 'libhlmo.so'
lib = C.CDLL(str(LIBRARY))
S, I, Z, P = C.c_char_p, C.c_int, C.c_size_t, C.c_void_p
IP = C.POINTER(I)

def signature(name, result, *args):
    function = getattr(lib, 'hlmo_' + name)
    function.argtypes = args
    function.restype = result
    return function

if signature('native_abi', I)() != 1:
    raise RuntimeError('Incompatible HLMO native library ABI')

EMIT = C.CFUNCTYPE(None, I, I)
HOME = C.CFUNCTYPE(None)
keys_new = signature('keys_new', P, I, IP, Z)
keys_free = signature('keys_free', None, P)
keys_release = signature('keys_release', None, P)
keys_active = signature('keys_active', Z, P, IP, Z)
keys_reconcile = signature('keys_reconcile', Z, P, IP, Z)
keys_event = signature('keys_event', None, P, I, I, I, C.c_double, C.c_double, EMIT, HOME)
keys_tick = signature('keys_tick', Z, P, C.c_double, C.c_double, EMIT, HOME)

class Network(C.Structure):
    _fields_ = [('ssid', S), ('folded', S), ('active', I), ('signal', I)]

class Partition(C.Structure):
    _fields_ = [('type', S), ('fstype', S), ('label', S), ('uuid', S),
                ('read_only', I), ('mounted', I), ('nested', I)]

class Volume(C.Structure):
    _fields_ = [('available', I), ('level', I), ('muted', I), ('fixed', I)]

_split_fields = signature('split_fields', Z, P)
unique_networks = signature('unique_networks', Z, C.POINTER(Network), Z, C.POINTER(Z))
classify = signature('classify', I, I, S, S, S, S, S)
disk_eligible = signature('disk_eligible', I, C.POINTER(Partition), C.POINTER(Partition), Z)
partition_eligible = signature('partition_eligible', I, C.POINTER(Partition))
jellyfin_url = signature('jellyfin_url', I, S, P, Z)
schedule_valid = signature('schedule_valid', I, S, S)
volume_changed = signature('volume_changed', I, C.POINTER(Volume), C.POINTER(Volume), I)
_atomic_write = signature('atomic_write', I, S, P, Z, C.c_uint, I)
_update_policy = signature('update_policy', I, S, S, S, S)

def encode(value):
    return value.encode('utf-8') if value is not None else None

def split_fields(line):
    payload = line.encode('utf-8')
    if b'\0' in payload:
        raise ValueError('NUL in NetworkManager output')
    buffer = C.create_string_buffer(payload)
    count = _split_fields(buffer)
    return [part.decode('utf-8') for part in buffer.raw.split(b'\0')[:count]]

def atomic_write(path, data, mode=0o600, durable=True):
    if not isinstance(data, bytes):
        raise TypeError('Expected bytes')
    error = _atomic_write(os.fsencode(path), data, len(data), mode, durable)
    if error:
        raise OSError(error, os.strerror(error), str(path))

def update_policy(mode, enabled, policy, pins):
    error = _update_policy(encode(mode), os.fsencode(enabled), os.fsencode(policy), os.fsencode(pins))
    if error:
        raise OSError(error, os.strerror(error), str(policy))

transitions_new = signature('transitions_new', P)
transitions_free = signature('transitions_free', None, P)
transitions_put = signature('transitions_put', I, P, S)
transitions_get = signature('transitions_get', I, P, P, Z, I)
transitions_finish = signature('transitions_finish', None, P, S)
