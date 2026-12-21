# SPDX-License-Identifier: GPL-3.0-or-later
import ctypes as C
import urllib.request
import unicodedata
import native_core as native

def jellyfin_url(value):
    if not isinstance(value,str) or len(value)>256 or any(c.isspace() for c in value) or '\0' in value:
        raise RuntimeError('Enter a valid Jellyfin server address')
    authority = value.split('://', 1)[-1].split('/', 1)[0]
    if any(c in unicodedata.normalize('NFKC', authority.replace(':','').replace('@',''))
           for c in '/?#@:'):
        raise RuntimeError('Use an HTTP or HTTPS server address without credentials')
    buffer = C.create_string_buffer(1050)
    if native.jellyfin_url(native.encode(value), buffer, len(buffer)):
        raise RuntimeError('Use an HTTP or HTTPS server address without credentials')
    return buffer.value.decode('utf-8')

def check_url(url,user_agent='HLMO TV'):
    # Reachability check, not an authentication or certificate bypass.
    try:
        req=urllib.request.Request(url,method='GET',headers={'User-Agent':user_agent})
        with urllib.request.urlopen(req,timeout=5) as response: return 'Server reachable'
    except urllib.error.HTTPError as e:
        if e.code in (401,403,405): return 'Server reachable (authentication may be required)'
        raise RuntimeError('Server returned HTTP '+str(e.code)) from None
    except (OSError,ValueError) as e: raise RuntimeError('Server could not be reached. Check the address and network.') from None

