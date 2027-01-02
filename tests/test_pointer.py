# SPDX-License-Identifier: GPL-3.0-or-later
import pathlib
import runpy
import shutil
import struct
import subprocess
import tempfile
import unittest

APP = pathlib.Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'

class PointerCompatibility(unittest.TestCase):
    def test_transparent_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            runpy.run_path(str(APP/'make_cursor_theme.py'))['generate'](tmp)
            data = (pathlib.Path(tmp)/'default/cursors/left_ptr').read_bytes()
            self.assertEqual(data[:4], b'Xcur')
            self.assertEqual(struct.unpack('<15I', data[4:64]),
                (16, 0x10000, 1, 0xfffd0002,32,28,36,0xfffd0002,32,1,32,32,0,0,0))
            self.assertEqual(data[64:], bytes(32*32*4))

    def test_mouse_interface_detection(self):
        import importlib.util
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        names='EV_REL EV_ABS EV_KEY REL_X REL_Y ABS_X ABS_Y BTN_LEFT BTN_TOOL_FINGER BTN_SIDE BTN_BACK BTN_EXTRA BTN_FORWARD KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_ENTER KEY_OK KEY_A'.split()
        codes=SimpleNamespace(**{key:i for i,key in enumerate(names)})
        spec=importlib.util.spec_from_file_location('pointer_devices_fixture',APP/'input_devices.py')
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,evdev=SimpleNamespace(InputDevice=None,list_devices=lambda:[],ecodes=codes)):
            spec.loader.exec_module(module)
        mouse={codes.EV_REL:[codes.REL_X,codes.REL_Y],codes.EV_KEY:[codes.BTN_LEFT]}
        self.assertTrue(module.pointer_only(mouse))
        self.assertFalse(module.pointer_only({codes.EV_KEY:[codes.KEY_UP,codes.KEY_ENTER]}))
        self.assertFalse(module.pointer_only({**mouse,codes.EV_KEY:[codes.BTN_LEFT,codes.KEY_UP]}))
        pad={codes.EV_ABS:[codes.ABS_X,codes.ABS_Y],codes.EV_KEY:[codes.BTN_TOOL_FINGER]}
        self.assertTrue(module.pointer_only(pad))
        for code in (codes.BTN_SIDE,codes.BTN_BACK):
            self.assertEqual(module.mouse_side_action(code),'Back')
        for code in (codes.BTN_EXTRA,codes.BTN_FORWARD):
            self.assertEqual(module.mouse_side_action(code),'Home')
        self.assertIsNone(module.mouse_side_action(codes.BTN_LEFT))

    def test_mouse_thumb_buttons_route_to_appliance_without_mouse_grab(self):
        import importlib.util
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        names='EV_REL EV_ABS EV_KEY EV_SYN SYN_DROPPED SYN_REPORT REL_X REL_Y REL_WHEEL ABS_X ABS_Y BTN_LEFT BTN_TOOL_FINGER BTN_SIDE BTN_BACK BTN_EXTRA BTN_FORWARD KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_ENTER KEY_KPENTER KEY_OK KEY_SELECT KEY_A KEY_BACK KEY_ESC KEY_F11 KEY_F12 KEY_HOMEPAGE KEY_HOME KEY_POWER KEY_SLEEP KEY_VOLUMEUP KEY_VOLUMEDOWN KEY_MUTE BUS_BLUETOOTH'.split()
        codes=SimpleNamespace(**{key:i for i,key in enumerate(names,1)})
        def load(name,path):
            spec=importlib.util.spec_from_file_location(name,APP/path)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            return module
        for modal,standby in ((False,False),(True,False),(False,True)):
            with self.subTest(modal=modal,standby=standby):
                keys=[codes.BTN_LEFT,codes.BTN_SIDE,codes.BTN_EXTRA]
                mouse=Mock(path='/dev/input/event4',name='Mouse',phys='usb',uniq='',
                           info=SimpleNamespace(vendor=1,product=2,bustype=3))
                mouse.capabilities.return_value={codes.EV_KEY:keys,codes.EV_REL:[codes.REL_X,codes.REL_Y]}
                mouse.active_keys.return_value=[]
                events=[SimpleNamespace(type=codes.EV_REL,code=codes.REL_WHEEL,value=1)]
                for code in keys:
                    events.extend(SimpleNamespace(type=codes.EV_KEY,code=code,value=value) for value in (1,2,0))
                mouse.read.side_effect=[iter(events)]
                evdev=SimpleNamespace(InputDevice=lambda _:mouse,list_devices=lambda:[mouse.path],ecodes=codes)
                overlay=SimpleNamespace(visible=modal,pending=None,consume_standby=Mock(return_value=standby),key=Mock(),pointer_button=Mock())
                idle=SimpleNamespace(standby=standby,activity=Mock(return_value=False))
                remote=Mock()
                for name in ('should_grab','quarantined','learning','capture'):
                    getattr(remote,name).return_value=False
                virtual=Mock()
                commands=Mock()
                with patch.dict(sys.modules,evdev=evdev):
                    devices=load('thumb_input_devices','input_devices.py')
                    with patch.dict(sys.modules,input_devices=devices,device=SimpleNamespace(read=lambda:{'remote':{}}),
                        appearance=SimpleNamespace(),remote=remote,idle=SimpleNamespace(idle=idle),
                        power_overlay=SimpleNamespace(overlay=overlay),injection=SimpleNamespace(VirtualRemote=lambda:virtual)):
                        # key_state has no external dependencies and is already
                        # used by the normal remote tests.
                        sys.path.insert(0,str(APP))
                        try:worker=load('thumb_inputs','inputs.py')
                        finally:sys.path.pop(0)
                class Stop:
                    done=False
                    def is_set(self):return self.done
                stop=Stop()
                def read_ready(*args):
                    stop.done=True
                    return [mouse],[],[]
                worker.threading=SimpleNamespace(Thread=lambda **_:SimpleNamespace(start=lambda:None))
                worker.select=SimpleNamespace(select=read_ready)
                worker.input_worker(stop,commands,Mock())
                if modal:
                    mouse.grab.assert_not_called()
                    self.assertEqual([x.args for x in overlay.pointer_button.call_args_list],[(mouse.path,1),(mouse.path,2),(mouse.path,0)])
                    overlay.key.assert_called_once_with('back')
                    virtual.emit.assert_not_called()
                    commands.put.assert_called_once_with('Home')
                elif standby:
                    mouse.grab.assert_not_called()
                    virtual.emit.assert_not_called()
                    commands.put.assert_not_called()
                else:
                    mouse.grab.assert_not_called()
                    self.assertEqual([x.args for x in virtual.emit.call_args_list],
                        [(codes.KEY_ESC,1),(codes.KEY_ESC,0)])
                    commands.put.assert_called_once_with('Home')
                    overlay.key.assert_not_called()

    def test_remote_ok_and_power_route_with_and_without_overlay(self):
        import importlib.util
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        names='EV_REL EV_ABS EV_KEY EV_SYN SYN_DROPPED SYN_REPORT REL_X REL_Y ABS_X ABS_Y BTN_LEFT BTN_TOOL_FINGER BTN_SIDE BTN_BACK BTN_EXTRA BTN_FORWARD KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_ENTER KEY_KPENTER KEY_OK KEY_SELECT KEY_A KEY_BACK KEY_ESC KEY_F11 KEY_F12 KEY_HOMEPAGE KEY_HOME KEY_POWER KEY_SLEEP KEY_VOLUMEUP KEY_VOLUMEDOWN KEY_MUTE BUS_BLUETOOTH'.split()
        codes=SimpleNamespace(**{key:i for i,key in enumerate(names,1)})
        def load(name,path):
            spec=importlib.util.spec_from_file_location(name,APP/path)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            return module
        for modal,grabbed,learned in ((False,True,False),(False,True,True),
                                      (True,True,False),(True,True,True),(True,False,True)):
            with self.subTest(modal=modal,grabbed=grabbed,learned=learned):
                key=codes.KEY_SELECT if learned else codes.KEY_OK
                keys=[key,codes.KEY_DOWN,codes.KEY_POWER]
                d=Mock(path='/dev/input/event7',name='TV Remote',phys='bluetooth',uniq='test',
                       info=SimpleNamespace(vendor=1,product=2,bustype=codes.BUS_BLUETOOTH))
                d.capabilities.return_value={codes.EV_KEY:keys}
                # A physically held key defers claiming the interface.
                d.active_keys.return_value=[] if grabbed else [key]
                events=[SimpleNamespace(type=codes.EV_KEY,code=code,value=value)
                        for code in keys for value in (1,0)]
                d.read.side_effect=([iter([])] if grabbed else [])+[iter(events)]
                evdev=SimpleNamespace(InputDevice=lambda _:d,list_devices=lambda:[d.path],ecodes=codes)
                overlay=SimpleNamespace(visible=modal,pending=None,consume_standby=Mock(return_value=False),key=Mock())
                remote=Mock()
                for name in ('should_grab','quarantined','learning','capture'):
                    getattr(remote,name).return_value=False
                virtual=Mock()
                commands=Mock()
                config={'remote':{'device':'bluetooth:test','keys':{str(key):codes.KEY_ENTER}} if learned else {}}
                with patch.dict(sys.modules,evdev=evdev):
                    devices=load('remote_input_devices','input_devices.py')
                    with patch.dict(sys.modules,input_devices=devices,device=SimpleNamespace(read=lambda:config),
                        appearance=SimpleNamespace(),remote=remote,idle=SimpleNamespace(idle=SimpleNamespace(standby=False,activity=lambda:False)),
                        power_overlay=SimpleNamespace(overlay=overlay),injection=SimpleNamespace(VirtualRemote=lambda:virtual)):
                        sys.path.insert(0,str(APP))
                        try: worker=load('remote_inputs','inputs.py')
                        finally:sys.path.pop(0)
                class Stop:
                    done=False
                    def is_set(self):return self.done
                stop=Stop()
                def read_ready(*args):
                    stop.done=True
                    return [d],[],[]
                worker.threading=SimpleNamespace(Thread=lambda **_:SimpleNamespace(start=lambda:None))
                worker.select=SimpleNamespace(select=read_ready)
                worker.input_worker(stop,commands,Mock())
                commands.put.assert_called_once_with('Power')
                if modal:
                    self.assertEqual([x.args for x in overlay.key.call_args_list],[('ok',),('next',)])
                    virtual.emit.assert_not_called()
                else:
                    self.assertEqual([x.args for x in virtual.emit.call_args_list],
                        [(codes.KEY_ENTER,1),(codes.KEY_ENTER,0),(codes.KEY_DOWN,1),(codes.KEY_DOWN,0)])
                    overlay.key.assert_not_called()

    def test_disconnect_ioctl_failure_does_not_stop_other_remote(self):
        import importlib.util
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        names='EV_REL EV_ABS EV_KEY EV_SYN SYN_DROPPED SYN_REPORT REL_X REL_Y ABS_X ABS_Y BTN_LEFT BTN_TOOL_FINGER BTN_SIDE BTN_BACK BTN_EXTRA BTN_FORWARD KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_ENTER KEY_KPENTER KEY_OK KEY_SELECT KEY_A KEY_BACK KEY_ESC KEY_F11 KEY_F12 KEY_HOMEPAGE KEY_HOME KEY_POWER KEY_SLEEP KEY_VOLUMEUP KEY_VOLUMEDOWN KEY_MUTE BUS_BLUETOOTH'.split()
        codes=SimpleNamespace(**{key:i for i,key in enumerate(names,1)})
        def load(name,path):
            spec=importlib.util.spec_from_file_location(name,APP/path)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            return module
        for phase in ('discover','before-grab','after-grab','reconcile','resynchronize'):
            with self.subTest(phase=phase):
                def hid(path,name,uniq):
                    d=Mock(path=path,name=name,phys='bluetooth',uniq=uniq,
                           info=SimpleNamespace(vendor=1,product=2,bustype=codes.BUS_BLUETOOTH))
                    d.capabilities.return_value={codes.EV_KEY:[codes.KEY_OK,codes.KEY_POWER]}
                    d.active_keys.return_value=[]
                    return d
                bad=hid('/dev/input/event20','Razer Keyboard','razer')
                good=hid('/dev/input/event18','Xiaomi RC Keyboard','xiaomi')
                error=SystemError('<built-in function ioctl_EVIOCG_bits> returned NULL without setting an exception')
                if phase=='discover':
                    bad.capabilities.side_effect=error
                elif phase=='before-grab':
                    bad.active_keys.side_effect=[error]
                elif phase=='after-grab':
                    bad.active_keys.side_effect=[[],error]
                else:
                    bad.active_keys.side_effect=[[],[],error]
                bad.read.side_effect=[iter([]),iter([
                    SimpleNamespace(type=codes.EV_SYN,code=codes.SYN_DROPPED,value=0),
                    SimpleNamespace(type=codes.EV_SYN,code=codes.SYN_REPORT,value=0)])]
                events=[SimpleNamespace(type=codes.EV_KEY,code=code,value=value)
                        for code in (codes.KEY_OK,codes.KEY_POWER) for value in (1,0)]
                good.read.side_effect=[iter([]),iter(events)]
                all_devices={d.path:d for d in (bad,good)}
                evdev=SimpleNamespace(InputDevice=all_devices.__getitem__,list_devices=lambda:list(all_devices),ecodes=codes)
                overlay=SimpleNamespace(visible=False,pending=None,consume_standby=Mock(return_value=False),key=Mock())
                remote=Mock()
                for name in ('should_grab','quarantined','learning','capture'):
                    getattr(remote,name).return_value=False
                virtual=Mock()
                commands=Mock()
                with patch.dict(sys.modules,evdev=evdev):
                    devices=load('disconnect_input_devices','input_devices.py')
                    with self.assertRaisesRegex(SystemError,'unrelated'):
                        devices.evdev_query(Mock(side_effect=SystemError('unrelated')))
                    with patch.dict(sys.modules,input_devices=devices,device=SimpleNamespace(read=lambda:{'remote':{}}),
                        appearance=SimpleNamespace(),remote=remote,idle=SimpleNamespace(idle=SimpleNamespace(standby=False,activity=lambda:False)),
                        power_overlay=SimpleNamespace(overlay=overlay),injection=SimpleNamespace(VirtualRemote=lambda:virtual)):
                        sys.path.insert(0,str(APP))
                        try: worker=load('disconnect_inputs','inputs.py')
                        finally:sys.path.pop(0)
                class Stop:
                    done=False
                    def is_set(self):return self.done
                stop=Stop()
                ticks=0
                def read_ready(devices,*args):
                    nonlocal ticks
                    ticks+=1
                    if ticks==1:
                        return ([bad] if phase=='resynchronize' else []),[],[]
                    self.assertNotIn(bad,devices)
                    self.assertIn(good,devices)
                    bad.close.assert_called_once()
                    good.close.assert_not_called()
                    stop.done=True
                    return [good],[],[]
                worker.threading=SimpleNamespace(Thread=lambda **_:SimpleNamespace(start=lambda:None))
                worker.select=SimpleNamespace(select=read_ready)
                worker.input_worker(stop,commands,Mock())
                self.assertEqual(ticks,2)
                self.assertEqual([x.args for x in virtual.emit.call_args_list],
                                 [(codes.KEY_ENTER,1),(codes.KEY_ENTER,0)])
                commands.put.assert_called_once_with('Power')
                good.close.assert_called_once()

    @unittest.skipUnless(shutil.which('cc'), 'requires C compiler')
    def test_native_dispatch_compatibility(self):
        # Exercise the actual interposing function against a small WPE ABI
        # fixture; the image build compiles against distribution headers.
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d/'wpe').mkdir()
            (d/'wpe/wpe.h').write_text("""
#include <stdint.h>
struct wpe_view_backend { int unused; };
enum { wpe_input_pointer_event_type_motion, wpe_input_pointer_event_type_button };
enum { wpe_input_pointer_modifier_button1=1<<20, wpe_input_pointer_modifier_button2=1<<21,
       wpe_input_pointer_modifier_button3=1<<22 };
struct wpe_input_pointer_event { int type; uint32_t time; int x,y; uint32_t button,state,modifiers; };
void wpe_view_backend_dispatch_pointer_event(struct wpe_view_backend*, struct wpe_input_pointer_event*);
""")
            (d/'backend.c').write_text("""
#include <wpe/wpe.h>
struct wpe_input_pointer_event last;
void wpe_view_backend_dispatch_pointer_event(struct wpe_view_backend *b, struct wpe_input_pointer_event *e){ last=*e; }
""")
            (d/'main.c').write_text("""
#include <assert.h>
#include <stdlib.h>
#include <wpe/wpe.h>
#include <linux/input-event-codes.h>
extern struct wpe_input_pointer_event last;
int main(void){
  struct wpe_view_backend b;
  struct wpe_input_pointer_event e={wpe_input_pointer_event_type_button,1,20,30,BTN_LEFT,1,0};
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.button==1 && last.state==1 && last.modifiers==wpe_input_pointer_modifier_button1);
  assert(last.x==20 && last.y==30 && e.button==BTN_LEFT);
  e.type=wpe_input_pointer_event_type_motion;e.x=27;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.button==1 && last.x==27 && last.modifiers==wpe_input_pointer_modifier_button1);
  e.type=wpe_input_pointer_event_type_button;e.button=0;e.state=0;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.button==1 && last.state==0 && last.modifiers==0);
  e.button=2;e.state=1;e.modifiers=123;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.button==2 && last.modifiers==123);
  e.state=0;e.modifiers=0;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.button==2 && last.state==0);
  e.button=BTN_RIGHT;e.state=1;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.button==2 && last.modifiers==wpe_input_pointer_modifier_button2);
  e.button=0;e.state=0;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.button==2 && last.state==0);
  // Old Wayland sends raw side presses and unidentified releases.
  e.time=2;e.button=BTN_SIDE;e.state=1;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.time==1);
  e.type=wpe_input_pointer_event_type_motion;e.x=55;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.x==55 && last.button==0 && last.state==0);
  e.type=wpe_input_pointer_event_type_button;e.time=3;e.button=0;e.state=0;
  wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.time==2);
  // New Wayland forwards numbered releases; all four aliases are reserved.
  for(int n=4;n<=7;n++){
    e.button=n;e.state=1;wpe_view_backend_dispatch_pointer_event(&b,&e);
    e.state=0;wpe_view_backend_dispatch_pointer_event(&b,&e);
    assert(last.time==2);
  }
  e.button=1;e.state=1;wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.time==3 && last.button==1 && last.state==1);
  e.state=0;wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.state==0);
  // Direct DRM retains primary button representation, filters raw side aliases.
  unsetenv("WAYLAND_DISPLAY");
  for(int n=BTN_SIDE;n<=BTN_BACK;n++){
    e.button=n;e.time=4;e.state=1;wpe_view_backend_dispatch_pointer_event(&b,&e);
    e.state=0;wpe_view_backend_dispatch_pointer_event(&b,&e);
    assert(last.time==3);
  }
  e.button=BTN_LEFT;e.state=1;wpe_view_backend_dispatch_pointer_event(&b,&e);
  assert(last.time==4 && last.button==BTN_LEFT && last.state==1);
  return 0;
}
""")
            def cc(*args):subprocess.run(['cc','-I'+tmp,*args],cwd=d,check=True)
            cc('-shared','-fPIC','backend.c','-o','libfixture.so')
            cc('-shared','-fPIC',str(APP/'pointer_compat.c'),'-ldl','-o','compat.so')
            cc('main.c','-L.','-lfixture','-Wl,-rpath,'+tmp,'-o','test')
            import os
            subprocess.run([str(d/'test')],env={**os.environ,'LD_PRELOAD':str(d/'compat.so'),'WAYLAND_DISPLAY':'fixture'},check=True)
