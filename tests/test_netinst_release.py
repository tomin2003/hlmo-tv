# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import os
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, call

spec = importlib.util.spec_from_file_location('release', Path(__file__).resolve().parents[1]/'tools/netinst-release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class NetinstRelease(unittest.TestCase):
    def test_tag_validation(self):
        for tag in ('v0.18', 'v0.21.0', 'v1.0.0-rc.2'):
            self.assertEqual(release.validate_tag(tag), tag)
        for tag in ('v0.17', 'main', 'v1.0.0/../../', 'v1.0.0\n', 'v01.0.0', '--clobber'):
            with self.assertRaises(ValueError):
                release.validate_tag(tag)

    def test_manifest_strict_selection(self):
        line = 'a'*128+'  debian-13.2.0-amd64-netinst.iso'
        self.assertEqual(release.manifest_entry(line), ('debian-13.2.0-amd64-netinst.iso', 'a'*128))
        for invalid in (line.replace('13.2.0', '14.0.0'), line+'\n'+line,
                        line.replace('amd64', 'arm64'), 'wrong '+line.split()[1]):
            with self.assertRaises(ValueError):
                release.manifest_entry(invalid)

    def test_signature_fingerprint(self):
        fingerprint = next(iter(release.SIGNERS))
        def status(primary):
            return '[GNUPG:] VALIDSIG '+('0'*40)+' 2026-01-01 1 0 4 0 1 10 00 '+primary
        self.assertEqual(release.verified_signer(status(fingerprint)), fingerprint)
        with self.assertRaises(ValueError):
            release.verified_signer(status('0'*40))
        with self.assertRaises(ValueError):
            release.verified_signer('[GNUPG:] GOODSIG DEBIAN CD')

    def test_cache_integrity(self):
        data = b'verified'
        info = dict(name='debian-13.2.0-amd64-netinst.iso', url='https://example.invalid',
                    sha512=hashlib.sha512(data).hexdigest())
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            with patch.object(release, 'fetch', side_effect=lambda url, path: path.write_bytes(data)) as fetch:
                path = release.obtain_base(info, cache)
                self.assertEqual(release.obtain_base(info, cache), path)
                fetch.assert_called_once()
                path.write_bytes(b'corrupt')
                release.obtain_base(info, cache)
                self.assertEqual(fetch.call_count, 2)
            path.unlink()
            with patch.object(release, 'fetch', side_effect=lambda url, path: path.write_bytes(b'bad')):
                with self.assertRaisesRegex(ValueError, 'SHA512 mismatch'):
                    release.obtain_base(info, cache)
                self.assertFalse(path.exists())

    def test_publication_flags(self):
        cases=[
            ('v0.23.0-rc.1','push','true',['--latest=false','--prerelease']),
            ('v0.23.0','workflow_dispatch','true',['--latest']),
            ('v0.21.0','workflow_dispatch','false',['--latest=false']),
            ('v0.23.0','push','false',[]),
        ]
        for tag,event,latest,expected in cases:
            with patch.dict(os.environ, {'GITHUB_EVENT_NAME':event,'HLMO_RELEASE_LATEST':latest}):
                self.assertEqual(release.publication_flags(tag),expected)

    def test_publish_existing_assets_and_tag_move(self):
        tag = 'v0.21.0'
        sha = 'a'*40
        name = release.filename(tag)
        with tempfile.TemporaryDirectory() as tmp:
            assets = Path(tmp)
            iso = assets/name
            iso.write_bytes(b'image')
            digest = release.digest(iso)
            checksum = assets/(name+'.sha256')
            checksum.write_text(f'{digest}  {name}\n')
            metadata = assets/(name+'.build-info')
            metadata.write_text(f'revision={sha}\nversion=0.21.0\niso_sha256={digest}\n')
            existing = subprocess.CompletedProcess([], 0, json.dumps({'assets':[{'name': name}], 'isDraft':False}), '')
            ref = sha+'\trefs/tags/'+tag
            with patch.object(release, 'resolve', return_value=sha), patch.object(release, 'output', return_value=ref), \
                 patch.object(release.subprocess, 'run', return_value=existing), patch.object(release, 'run') as command:
                with self.assertRaisesRegex(ValueError, 'already exist'):
                    release.publish(tag, assets)
                command.assert_not_called()
                existing.stdout = json.dumps({'assets':[], 'isDraft':False})
                release.publish(tag, assets)
                self.assertEqual(command.call_args_list, [call('gh', 'release', 'upload', tag, p) for p in (checksum, metadata, iso)])
            with patch.object(release, 'resolve', return_value=sha), patch.object(release, 'output', return_value='b'*40+'\trefs/tags/'+tag):
                with self.assertRaisesRegex(ValueError, 'Remote tag changed'):
                    release.publish(tag, assets)
            iso.write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                release.publish(tag, assets)

    def test_verify_image_rejects_bad_embedded_version_and_boot_entries(self):
        import gzip
        import io
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            import shutil
            root = Path(tmp)
            source = root/'source'
            (source/'config/netinst').mkdir(parents=True)
            installer = source/'config/netinst/install-target'
            installer.write_bytes(b'installer')
            preseed = source/'config/netinst/preseed.cfg'
            preseed.write_bytes(b'preseed')
            fixture = root/'disc'
            (fixture/'hlmo').mkdir(parents=True)
            (fixture/'install.amd/gtk').mkdir(parents=True)
            (fixture/'hlmo/install-target').write_bytes(installer.read_bytes())
            paths = ['hlmo/payload.tar', 'hlmo/install-target', 'install.amd/initrd.gz', 'install.amd/gtk/initrd.gz']
            for path in paths[2:]:
                (fixture/path).write_bytes(gzip.compress(b'fake cpio archive'))
            def payload(version):
                with tarfile.open(fixture/paths[0], 'w') as archive:
                    info = tarfile.TarInfo('./root/opt/hlmo-tv/VERSION')
                    data = version.encode()
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))
                (fixture/'md5sum.txt').write_text(''.join(f'{release.digest(fixture/path, "md5")}  ./{path}\n' for path in paths))
            def execute(*args, **kwargs):
                if args[0] == 'cpio':
                    self.assertEqual(kwargs['input'], b'fake cpio archive')
                    return subprocess.CompletedProcess(args, 0, preseed.read_bytes())
                for i, value in enumerate(args):
                    if value == '-extract':
                        shutil.copyfile(fixture/args[i+1].lstrip('/'), args[i+2])
            report = 'El Torito boot img : 1 BIOS y none\nEl Torito boot img : 2 UEFI y none'
            with patch.object(release, 'output', return_value=report) as boot, patch.object(release, 'run', side_effect=execute):
                payload('0.21.0')
                release.verify_iso(root/'image.iso', source, 'v0.21.0')
                payload('0.18')
                with self.assertRaisesRegex(ValueError, 'version mismatch'):
                    release.verify_iso(root/'image.iso', source, 'v0.21.0')
                boot.return_value = report.splitlines()[0]
                with self.assertRaisesRegex(ValueError, 'Missing bootable UEFI'):
                    release.verify_iso(root/'image.iso', source, 'v0.21.0')
