# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply secrets through NetworkManager's system bus, never through argv."""
import time
import uuid
import dbus

def connect(ssid, password, security, interface, bssid=None, hidden=False):
    service='org.freedesktop.NetworkManager'
    bus=dbus.SystemBus()
    def obj(path,iface): return dbus.Interface(bus.get_object(service,path),iface)
    nm=obj('/org/freedesktop/NetworkManager',service)
    dev=nm.GetDeviceByIpIface(interface)
    props=lambda path,iface,key: obj(path,'org.freedesktop.DBus.Properties').Get(iface,key)
    access='/'
    ssid_bytes=ssid.encode('utf-8')
    if bssid:
        for ap in obj(dev,service+'.Device.Wireless').GetAccessPoints():
            if str(props(ap,service+'.AccessPoint','HwAddress')).lower()==bssid.lower():
                access=ap
                # The displayed name may have been escaped or converted by
                # nmcli. Use the actual advertised SSID octets for association.
                ssid_bytes=bytes(props(ap,service+'.AccessPoint','Ssid'))
                break
        else: raise RuntimeError('Network disappeared. Scan again.')
    settings=obj('/org/freedesktop/NetworkManager/Settings',service+'.Settings')
    auth='sae' if 'WPA3' in security and 'WPA2' not in security else 'wpa-psk' if 'WPA' in security else ''
    if security.strip('- ') and not auth or '802.1X' in security: raise RuntimeError('Unsupported network authentication')
    wireless={'ssid':dbus.ByteArray(ssid_bytes),'mode':'infrastructure','hidden':dbus.Boolean(hidden)}
    profile={'connection':{'id':ssid,'type':'802-11-wireless','uuid':str(uuid.uuid4()),'autoconnect':dbus.Boolean(True)},'802-11-wireless':wireless}
    if auth: profile['802-11-wireless-security']={'key-mgmt':auth,'psk':password}
    compatible=set(map(str,props(dev,service+'.Device','AvailableConnections')))
    matches=[]
    for path in settings.ListConnections():
        entry=obj(path,service+'.Settings.Connection')
        data=entry.GetSettings()
        if str(path) not in compatible or bytes(data.get('802-11-wireless',{}).get('ssid',[]))!=ssid_bytes: continue
        if data.get('802-11-wireless-security',{}).get('key-mgmt','')!=auth: continue
        matches.append((path,entry,data))
    if len(matches)>1:raise RuntimeError('Several saved profiles match. Select one by UUID.')
    previous=None
    created=None
    try:
        if matches:
            path,entry,data=matches[0]
            if password and auth:
                previous=entry.GetSettings()
                secrets=entry.GetSecrets('802-11-wireless-security')
                previous['802-11-wireless-security'].update(secrets.get('802-11-wireless-security',{}))
                data['802-11-wireless-security']['psk']=password
                entry.Update(data)
            active=nm.ActivateConnection(path,dev,access)
        else:
            created,active=nm.AddAndActivateConnection(dbus.Dictionary(profile,signature='sa{sv}'),dev,access)
        for _ in range(70):
            state=int(props(active,service+'.Connection.Active','State'))
            if state==2:return
            if state>=3:break
            time.sleep(.5)
        raise RuntimeError('Wi-Fi activation failed. Check the credentials and signal.')
    except Exception:
        if previous is not None:
            entry.Update(previous)
        elif created is not None:
            obj(created,service+'.Settings.Connection').Delete()
        raise
