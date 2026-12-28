# SPDX-License-Identifier: GPL-3.0-or-later
"""Test the new installer without touching devices or requiring a VM."""
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'config/includes.chroot/opt/hlmo-tv'))
sys.path.insert(0,str(ROOT/'config/appliance-setup'))
import disks
import backend
import server


class DiskInventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.swaps = self.root/'swaps'
        self.swaps.write_text('Filename Type Size Used Priority\n')

    def device(self,name='sda',number=0,kind='disk',**kwargs):
        node = self.root/'class/block'/name
        (node/'holders').mkdir(parents=True)
        (node/'diskseq').write_text('12')
        result = {'name':name,'path':'/dev/'+name,'type':kind,'size':32*1024**3,
                  'ro':False,'mountpoints':[None],'maj:min':f'8:{number}',
                  'vendor':'VMware,  ','model':' Virtual disk  ','serial':'123'}
        result.update(kwargs)
        return result

    def scan(self,*nodes):
        def stat_node(path):
            node = next(n for d in nodes for n in disks.descendants(d) if n['path']==path)
            major,minor=map(int,node['maj:min'].split(':'))
            return SimpleNamespace(st_mode=stat.S_IFBLK,st_rdev=os.makedev(major,minor))
        return disks.inventory(nodes,self.root,stat_node,self.swaps)

    def test_correct_label_and_identity(self):
        disk=self.device()
        found=self.scan(disk)
        self.assertEqual(found[0]['label'],'VMware Virtual disk')
        self.assertEqual(found[0]['sequence'],'12')
        self.assertEqual(disks.verify(found[0], lambda:self.scan(disk)),found[0])
        (self.root/'class/block/sda/diskseq').write_text('13')
        with self.assertRaises(RuntimeError):
            disks.verify(found[0],lambda:self.scan(disk))

    def test_reject_all_protected_disks(self):
        disk=self.device()
        part=self.device('sda1',1,'part',mountpoints=['/run/live/medium'])
        disk['children']=[part]
        self.assertEqual(self.scan(disk),[])
        part['mountpoints']=[None]
        (self.root/'class/block/sda1/holders/dm-0').touch()
        self.assertEqual(self.scan(disk),[])
        (self.root/'class/block/sda1/holders/dm-0').unlink()
        self.swaps.write_text('Filename Type Size Used Priority\n/dev/sda1 partition 1 0 -2\n')
        self.assertEqual(self.scan(disk),[])
        self.swaps.write_text('Filename Type Size Used Priority\n')
        disk['ro']=True
        self.assertEqual(self.scan(disk),[])
        disk['ro']=False
        disk['size']=1024
        self.assertEqual(self.scan(disk),[])

    def test_layout(self):
        self.assertIn('C12A7328',disks.layout(True))
        self.assertIn('21686148',disks.layout(False))
        self.assertEqual(disks.partition_path('/dev/sda',2),'/dev/sda2')
        self.assertEqual(disks.partition_path('/dev/nvme0n1',2),'/dev/nvme0n1p2')


class SetupAPI(unittest.TestCase):
    def setUp(self):
        self.setup=server.Setup()
        self.headers={'Host':server.HOST,'X-Setup-Token':self.setup.token,'Origin':'http://'+server.HOST}
        self.drive={'path':'/dev/sda','sequence':'12','name':'sda'}
        self.patch=patch.object(disks,'inventory',return_value=[self.drive])
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def call(self,path,data,headers=None):
        return self.setup.dispatch('POST','/api/'+path,headers or self.headers,data)

    def test_requires_confirmation_and_single_use_ticket(self):
        with patch.object(self.setup.job,'start') as start, patch.object(disks,'verify'):
            with self.assertRaises(server.APIError):
                self.call('install',{'erase':True,'ticket':'bogus'})
            review=self.call('review',{'path':'/dev/sda','sequence':'12','zone':'Europe/Budapest'})
            with self.assertRaises(server.APIError):
                self.call('install',{'ticket':review['ticket'],'erase':False})
            start.assert_not_called()
            self.call('install',{'ticket':review['ticket'],'erase':True})
            start.assert_called_once_with(self.drive,'Europe/Budapest')
            with self.assertRaises(server.APIError):
                self.call('install',{'ticket':review['ticket'],'erase':True})

    def test_csrf_and_disk_change(self):
        for headers in ({'Host':'evil.test'}, {'Host':server.HOST}, {**self.headers,'Origin':'https://evil.test'}):
            with self.assertRaises(server.APIError):
                self.call('review',{},headers)
        review=self.call('review',{'path':'/dev/sda','sequence':'12','zone':'Europe/Budapest'})
        with patch.object(disks,'verify',side_effect=RuntimeError('changed')),patch.object(self.setup.job,'start') as start:
            with self.assertRaises(RuntimeError):
                self.call('install',{'ticket':review['ticket'],'erase':True})
            start.assert_not_called()

    def test_region_list(self):
        regions=server.country_list()
        hu=next(r for r in regions if r['code']=='HU')
        self.assertEqual(hu['zones'],['Europe/Budapest'])
        self.assertFalse(backend.zone_exists('../../etc/passwd'))

    def test_preflight_failure_and_reset(self):
        job=self.setup.job
        with patch.object(backend,'require_live',side_effect=RuntimeError('Not setup media')),patch.object(job,'command') as cmd:
            job.worker(self.drive,'Europe/Budapest')
            cmd.assert_not_called()
        self.assertEqual(job.snapshot()['state'],'failed')
        self.assertFalse(job.snapshot()['wrote'])
        self.assertTrue(job.reset())
        job.state='failed';job.wrote=True
        self.assertFalse(job.reset())

    def test_network_failure_before_write(self):
        job=self.setup.job
        with patch.object(backend,'require_live'),patch.object(backend,'require_supported_firmware'),patch.object(backend,'check_network',side_effect=RuntimeError('offline')),patch.object(job,'command') as cmd:
            job.worker(self.drive,'Europe/Budapest')
            cmd.assert_not_called()
        self.assertFalse(job.snapshot()['wrote'])


class BuildSetup(unittest.TestCase):
    def test_staged_runtime_and_payload_are_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime=Path(tmp)/'runtime'
            media=Path(tmp)/'hlmo'
            subprocess.run(['sh','config/appliance-setup/stage-runtime',str(runtime)],cwd=ROOT,check=True)
            subprocess.run(['sh','config/appliance-setup/stage',str(media)],cwd=ROOT,check=True)
            conf=runtime/'config'
            root=conf/'includes.chroot'
            boot=root/'usr/lib/hlmo-setup-runtime'
            setup=media/'setup'
            self.assertTrue((boot/'webview.py').is_file())
            self.assertFalse((boot/'server.py').exists())
            self.assertFalse((boot/'payload').exists())
            self.assertEqual((boot/'runtime-abi').read_bytes(),(media/'runtime-abi').read_bytes())
            self.assertEqual((conf/'includes.binary/hlmo-runtime/runtime-abi').read_bytes(),(media/'runtime-abi').read_bytes())
            self.assertTrue((setup/'static/setup.js').is_file())
            self.assertEqual((setup/'static/palette.css').read_bytes(),
                             (ROOT/'config/includes.chroot/opt/hlmo-tv/static/palette.css').read_bytes())
            self.assertIn('ConditionKernelCommandLine=hlmo.setup=1',(root/'etc/systemd/system/hlmo-setup.service').read_text())
            self.assertFalse((root/'opt/hlmo-tv').exists())
            with tarfile.open(media/'payload/payload.tar') as payload:
                self.assertIn('./root/opt/hlmo-tv/app.py',payload.getnames())
                self.assertNotIn('./root/usr/lib/hlmo-setup-runtime',payload.getnames())
            check=['sha256sum','--strict','-c','SHA256SUMS']
            self.assertEqual(subprocess.run(check,cwd=media,stdout=subprocess.DEVNULL).returncode,0)
            (setup/'static/setup.js').write_text('tampered')
            self.assertNotEqual(subprocess.run(check,cwd=media,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode,0)


class WorkerSequence(unittest.TestCase):
    def test_simulated_install_and_cleanup(self):
        for uefi in (False,True):
            with self.subTest(uefi=uefi), tempfile.TemporaryDirectory() as tmp:
                base=Path(tmp)
                boot,root=base/'part1',base/'part2'
                boot.touch();root.touch()
                payload=base/'payload';payload.mkdir()
                (payload/'payload.tar').touch();(payload/'install-target').touch()
                target=base/'target'
                commands=[]
                job=backend.Job()
                selected={'path':'/dev/sda','name':'sda','sequence':'12'}
                real_mkdtemp=tempfile.mkdtemp
                def create_temp(*args,**kw):
                    if kw.get('prefix')=='hlmo-target-':
                        target.mkdir();return str(target)
                    return real_mkdtemp(*args,**kw)
                def command(*args,**kwargs):
                    commands.append(args)
                    if args[0]=='debootstrap':
                        for directory in ('etc/default','tmp','usr/sbin','boot/grub','var/lib/hlmo-tv'):
                            (target/directory).mkdir(parents=True)
                    if args[:3]==('chroot',str(target),'update-grub'):
                        (target/'boot/grub/grub.cfg').write_text('fixture')
                    if args[:4]==('chroot',str(target),'/bin/sh','/tmp/hlmo-install-target'):
                        (target/'var/lib/hlmo-tv/first-boot-pending').touch()
                with patch.object(backend,'require_live'),patch.object(backend,'require_supported_firmware'),patch.object(backend,'check_network'),patch.object(backend,'is_uefi',return_value=uefi),patch.object(backend,'PAYLOAD',payload),patch.object(backend,'verify_partition'),patch.object(backend,'copy_network_profiles'),patch.object(backend.disks,'verify',return_value=selected),patch.object(backend.disks,'partition_path',side_effect=lambda _,n:str(boot if n==1 else root)),patch.object(backend.shutil,'which',return_value='/usr/bin/tool'),patch.object(backend.tempfile,'mkdtemp',side_effect=create_temp),patch.object(backend.subprocess,'check_output',return_value='TEST-UUID\n'),patch.object(job,'command',side_effect=command):
                    job.worker(selected,'Europe/Budapest')
                state=job.snapshot()
                self.assertEqual(state['state'],'complete',state['error'])
                self.assertTrue(state['wrote'])
                names=[c[0] for c in commands]
                self.assertLess(names.index('sfdisk'),names.index('mkfs.ext4'))
                self.assertLess(names.index('mkfs.ext4'),names.index('debootstrap'))
                self.assertEqual(names.count('mount')-3,names.count('umount')) # --make-rslave after three bind mounts
                self.assertEqual(names[-1],'umount')
                grub=next(c for c in commands if 'grub-install' in c)
                self.assertIn('--target=x86_64-efi' if uefi else '--target=i386-pc',grub)
                self.assertEqual((target/'etc/localtime').readlink(),Path('/usr/share/zoneinfo/Europe/Budapest'))
                self.assertFalse((target/'usr/sbin/policy-rc.d').exists())

    def test_wifi_profile_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/'src';source.mkdir()
            (source/'wifi.nmconnection').write_text('fixture')
            (source/'bad.nmconnection').symlink_to('/etc/passwd')
            target=root/'target';target.mkdir()
            backend.copy_network_profiles(target,source)
            profiles=target/'etc/NetworkManager/system-connections'
            self.assertEqual((profiles/'wifi.nmconnection').stat().st_mode & 0o777,0o600)
            self.assertFalse((profiles/'bad.nmconnection').exists())
