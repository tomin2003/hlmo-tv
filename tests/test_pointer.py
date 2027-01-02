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
        names='EV_REL EV_ABS EV_KEY REL_X REL_Y ABS_X ABS_Y BTN_LEFT BTN_TOOL_FINGER KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_ENTER KEY_OK KEY_A'.split()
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
  return 0;
}
""")
            def cc(*args):subprocess.run(['cc','-I'+tmp,*args],cwd=d,check=True)
            cc('-shared','-fPIC','backend.c','-o','libfixture.so')
            cc('-shared','-fPIC',str(APP/'pointer_compat.c'),'-ldl','-o','compat.so')
            cc('main.c','-L.','-lfixture','-Wl,-rpath,'+tmp,'-o','test')
            import os
            subprocess.run([str(d/'test')],env={**os.environ,'LD_PRELOAD':str(d/'compat.so')},check=True)
