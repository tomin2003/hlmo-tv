import json
import os
import queue
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
from dispatch import Transitions
from key_state import KeyState
from storage import classify
from volumes import candidates
import config_store
from network import split_fields,unique_networks

class Core(unittest.TestCase):
    def setUp(self):
        self.events=[]
        self.state=KeyState(1,{2},lambda c,v:self.events.append((c,v)),lambda:self.events.append('home'))

    def test_press_and_repeat(self):
        for value in (1,1,2):self.state.event(8,2,value,0)
        self.state.tick(.2);self.state.tick(.5);self.state.tick(.51)
        self.state.release()
        self.assertEqual(self.events,[(2,1),(2,0),(2,1),(2,0)])

    def test_repeat_stops_after_missing_release(self):
        self.state.event(8,2,1,0)
        self.state.tick(.5)
        self.state.tick(8)
        self.assertEqual(self.events,[(2,1),(2,0),(2,1),(2,0)])
        self.state.reconcile([])
        self.state.tick(9)
        self.assertFalse(self.state.keys)

    def test_two_physical_keys_same_action(self):
        self.state.event(8,2,1,0)
        self.state.event(9,2,1,0)
        self.state.tick(.5)
        self.assertEqual(self.events,[(2,1),(2,0),(2,1),(2,0)])

    def test_lost_back_release_does_not_trigger_home(self):
        self.state.event(8,1,1,0)
        self.state.reconcile([])
        self.state.tick(2)
        self.assertFalse(self.events)

    def test_escape(self):
        self.state.event(8,1,1,0);self.state.event(8,1,0,.1)
        self.state.event(8,1,1,1);self.state.tick(2.5);self.state.tick(3);self.state.event(8,1,0,3)
        self.assertEqual(self.events,[(1,1),(1,0),'home'])

    def test_storage(self):
        root=dict(fstype='overlay',options='rw,relatime')
        self.assertEqual(classify(True,root,dict(source='tmpfs',options='rw',fstype='tmpfs')),('Stateless live',False))
        self.assertEqual(classify(True,root,dict(source='/dev/vdb1',options='rw',fstype='ext4')),('Persistent live',True))
        self.assertEqual(classify(False,root,None),('Installed',True))
        self.assertFalse(classify(False,dict(options='ro'),None)[1])

    def test_disk_guards(self):
        part=dict(path='/dev/vdb1',type='part',fstype='ext4',label='persistence',uuid='id',ro=False)
        disk=dict(type='disk',ro=False,children=[part])
        self.assertEqual(len(candidates([disk])),1)
        disk['children'].append(dict(type='part',mountpoints=['/run/live/medium']))
        self.assertFalse(candidates([disk]))

    def test_config(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(config_store,'STATE',Path(tmp)):
            p=Path(tmp)/'device.json'
            p.write_text('{"audio":"remember-me"}')
            self.assertEqual(config_store.save(ssh=False)['audio'],'remember-me')
            self.assertEqual(json.loads(p.read_text())['schema'],1)
            self.assertEqual(p.stat().st_mode & 0o777,0o600)
            p.write_text('{');self.assertRaises(RuntimeError,config_store.read)

    def test_dispatch(self):
        q=Transitions();q.put('Home');q.get(0);q.put('Home')
        self.assertRaises(queue.Empty,q.get,0);q.finish('Home')
        q.put('Home');self.assertEqual(q.get(0),'Home')

    def test_network(self):
        self.assertEqual(split_fields(r'Cafe\:West:WPA2'),['Cafe:West','WPA2'])
        weak=dict(ssid='Cafe',active='*',signal='40')
        self.assertEqual(unique_networks([weak,dict(ssid='Cafe',active='',signal='80')]),[weak])

    def test_unicode_network_command_output(self):
        from commands import execute
        from network import rows
        with patch.dict(os.environ, {'LC_ALL':'C','LANGUAGE':'hu'}):
            self.assertEqual(execute('locale','charmap'),'UTF-8')
            raw=execute('printf','%s',r'*:テスト用ネットワーク:AA\:BB\:CC\:DD\:EE\:FF:80:WPA2')
            with patch('network.nm',return_value=raw):
                self.assertEqual(rows('device','wifi','list'),
                                 [['*','テスト用ネットワーク','AA:BB:CC:DD:EE:FF','80','WPA2']])

    def test_jellyfin_address_defaults(self):
        from applications import jellyfin_url
        for address,expected in (
            ('192.168.1.10','http://192.168.1.10:8096/web/'),
            ('media.example.com','http://media.example.com/web/'),
            ('https://media.example.com','https://media.example.com/web/'),
            ('media.example.com:8443','http://media.example.com:8443/web/'),
            ('https://media.example.com/jellyfin','https://media.example.com/jellyfin/web/'),
            ('http://192.168.1.10','http://192.168.1.10/web/'),
            ('192.168.1.10:9000','http://192.168.1.10:9000/web/'),
        ):
            with self.subTest(address=address):self.assertEqual(jellyfin_url(address),expected)
