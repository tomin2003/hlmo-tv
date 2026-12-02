# SPDX-License-Identifier: GPL-3.0-or-later
"""Launch the renderer as the appliance browser account, with its own session bus."""
import os
import pwd

def account():
    return pwd.getpwnam('hlmo-browser')

def credentials():
    user=account()
    return dict(user=user.pw_uid,group=user.pw_gid,extra_groups=os.getgrouplist(user.pw_name,user.pw_gid))

def environment():
    return dict(HOME='/var/lib/hlmo-tv/data',XDG_RUNTIME_DIR='/run/hlmo-browser',
                XDG_DATA_HOME='/var/lib/hlmo-tv/data', XDG_CACHE_HOME='/var/lib/hlmo-tv/cache',
                XDG_CONFIG_HOME='/var/lib/hlmo-tv/config',
                DBUS_SESSION_BUS_ADDRESS='unix:path=/run/hlmo-browser/bus')
