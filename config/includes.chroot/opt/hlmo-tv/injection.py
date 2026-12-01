# SPDX-License-Identifier: GPL-3.0-or-later
from evdev import UInput,ecodes
from input_devices import VIRTUAL,VIRTUAL_PHYS

class VirtualRemote:
    allowed=set(range(1,256))|set(range(352,443))
    def __init__(self):
        self.device=UInput({ecodes.EV_KEY:sorted(self.allowed)},name=VIRTUAL,phys=VIRTUAL_PHYS,bustype=ecodes.BUS_VIRTUAL)
    def emit(self,code,value):
        if code in self.allowed:
            self.device.write(ecodes.EV_KEY,code,value)
            self.device.syn()
    def close(self):
        self.device.close()
