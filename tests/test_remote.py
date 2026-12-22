import importlib.util
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0,str(ROOT))

class Capture(unittest.TestCase):
    def setUp(self):
        names='UP DOWN LEFT RIGHT ENTER ESC HOMEPAGE VOLUMEUP VOLUMEDOWN MUTE F8 F11 HOME F12 POWER SLEEP'.split()
        codes=SimpleNamespace(EV_KEY=1,BUS_BLUETOOTH=5,KEY={},**{'KEY_'+name:i+10 for i,name in enumerate(names)})
        info=SimpleNamespace(vendor=2,product=4)
        self.d=SimpleNamespace(path='/dev/input/event4',name='pad',phys='usb-a',uniq='test',info=info)
        ev=SimpleNamespace(InputDevice=None,list_devices=lambda:[],ecodes=codes)
        spec=importlib.util.spec_from_file_location('remote_test',ROOT/'remote.py')
        self.r=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,evdev=ev):
            spec.loader.exec_module(self.r)
            self.inputs=sys.modules['input_devices']
        self.mapping={'device':self.r.identity(self.d),'keys':{'27':codes.KEY_LEFT}}
        self.saves=[]
        self.patches=[patch.object(self.r.device,'read',return_value={'remote':self.mapping}),patch.object(self.r.device,'save',side_effect=lambda **kw:self.saves.append(kw))]
        for p in self.patches:p.start();self.addCleanup(p.stop)
        self.r.pending={'device':self.r.identity(self.d),'until':time.monotonic()+10,'action':'up','ready':True}
    def event(self,value):
        return self.r.capture(self.d,SimpleNamespace(code=27,value=value,type=1))
    def test_connected_hint_source(self):
        hint_source=self.inputs.hint_source
        self.assertEqual(hint_source([],self.mapping,set()), 'keyboard')
        self.assertEqual(hint_source([self.d],self.mapping,set()), 'mapped')
        self.d.info.bustype=5
        self.d.name='Headphones'
        self.assertEqual(hint_source([self.d],self.mapping,set()), 'keyboard')
        self.assertEqual(hint_source([self.d],{}, {'pad'}), 'remote')
        self.d.name='Xiaomi RC'
        self.assertEqual(hint_source([self.d],self.mapping,set()), 'remote')
        self.assertEqual(hint_source([],{},set()), 'keyboard')

    def test_conflict_requires_confirmation(self):
        self.assertTrue(self.event(1));self.assertFalse(self.saves)
        self.assertRaises(RuntimeError,self.r.commit)
        self.assertTrue(self.event(0))
        self.r.pending['quiet_until']=0
        self.r.grabbed(self.d)
        self.assertRaises(RuntimeError,self.r.commit)
        self.r.commit(True)
        self.assertEqual(self.saves[0]['remote']['keys'],{'27':self.r.KEYS['up']})
    def test_cancel_and_timeout(self):
        self.event(1);self.r.cancel();self.assertFalse(self.saves)
        self.assertTrue(self.event(0))
        self.assertFalse(self.event(1))
        self.assertRaises(RuntimeError,self.r.commit)
    def test_disconnect(self):
        self.event(1);self.r.disconnected(self.d.path)
        self.assertFalse(self.r.consumed)

    def test_home_remap_suppresses_repeated_home_during_review(self):
        self.mapping['keys']['27']=self.r.KEYS['home']
        self.assertTrue(self.event(1))
        self.assertTrue(self.event(2))
        self.assertTrue(self.event(0))
        self.r.pending['quiet_until']=0
        self.r.grabbed(self.d)
        self.assertTrue(self.r.pending['released'])
        self.assertEqual(self.r.pending['conflict'],'home')
        self.assertTrue(self.event(1))
        self.assertTrue(self.event(0))
        self.r.commit(True)
        self.assertFalse(self.event(1))

    def test_learning_ignores_initial_held_button(self):
        self.r.pending['ready']=False
        self.assertTrue(self.event(1))
        self.assertNotIn('raw',self.r.pending)
        self.assertTrue(self.event(0))
        self.r.pending['quiet_until']=0
        self.r.grabbed(self.d)
        self.assertTrue(self.event(1))
        self.assertEqual(self.r.pending['raw'],'27')

