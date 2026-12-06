# SPDX-License-Identifier: GPL-3.0-or-later
import ipaddress, urllib.parse, urllib.request

def jellyfin_url(value):
    if not isinstance(value,str) or len(value)>256 or any(c.isspace() for c in value):
        raise RuntimeError('Enter a valid Jellyfin server address')
    bare='://' not in value
    if bare: value='http://'+value
    try:
        u=urllib.parse.urlsplit(value)
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError()
        port=u.port
        netloc=u.netloc
        if port is None and bare:
            try: ipaddress.IPv4Address(u.hostname)
            except ValueError: pass
            else: netloc+=':8096'
    except ValueError: raise RuntimeError('Use an HTTP or HTTPS server address without credentials') from None
    path=u.path.rstrip('/')
    if not path.endswith('/web'): path+='/web'
    return urllib.parse.urlunsplit((u.scheme,netloc,path+'/','',''))

def check_url(url,user_agent='HLMO TV'):
    # Reachability check, not an authentication or certificate bypass.
    try:
        req=urllib.request.Request(url,method='GET',headers={'User-Agent':user_agent})
        with urllib.request.urlopen(req,timeout=5) as response: return 'Server reachable'
    except urllib.error.HTTPError as e:
        if e.code in (401,403,405): return 'Server reachable (authentication may be required)'
        raise RuntimeError('Server returned HTTP '+str(e.code)) from None
    except (OSError,ValueError) as e: raise RuntimeError('Server could not be reached. Check the address and network.') from None

