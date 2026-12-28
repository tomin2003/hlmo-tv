# SPDX-License-Identifier: GPL-3.0-or-later
"""Build and publish versioned netinstall assets from reviewed source tags."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tarfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = 'config/includes.chroot/opt/hlmo-tv/VERSION'
TAG = re.compile(r'v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*))?(?:-rc\.[1-9]\d*)?\Z')
ISO = re.compile(r'debian-13\.\d+\.\d+-amd64-netinst\.iso\Z')
MIRROR = 'https://cdimage.debian.org/debian-cd/current/amd64/iso-cd/'
# Official stable CD signing keys listed at https://www.debian.org/CD/verify.
SIGNERS = {'DF9B9C49EAA9298432589D76DA87E80D6294BE9B',
           '10460DAD76165AD81FBC0CE9988021A964E6EA7D'}


def run(*args, cwd=ROOT, capture=False, **kwargs):
    return subprocess.run([str(a) for a in args], cwd=cwd, check=True,
                          stdout=subprocess.PIPE if capture else None, **kwargs)


def output(*args, **kwargs):
    return run(*args, capture=True, **kwargs).stdout.decode().strip()


def digest(path, algorithm='sha256'):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def validate_tag(tag):
    if not TAG.fullmatch(tag) or tag == 'v0.17':
        raise ValueError('Expected a supported HLMO TV netinstall version tag (v0.18 or later)')
    return tag


def resolve(tag):
    validate_tag(tag)
    sha = output('git', 'rev-parse', '--verify', 'refs/tags/'+tag+'^{commit}')
    run('git', 'merge-base', '--is-ancestor', sha, 'refs/remotes/origin/main')
    return sha


def fetch(url, path):
    run('curl', '--fail', '--location', '--silent', '--show-error',
        '--proto', '=https', '--proto-redir', '=https', '--retry', '3',
        '--connect-timeout', '20', '--max-time', '900', '--output', path, url)


def verified_signer(status):
    valid = []
    for line in status.splitlines():
        fields = line.split()
        if fields[:2] == ['[GNUPG:]', 'VALIDSIG']:
            if len(fields) >= 12 and fields[-1] in SIGNERS:
                valid.append(fields[-1])
    if not valid:
        raise ValueError('No valid signature from a pinned Debian CD signing key')
    return valid[0]


def manifest_entry(text):
    entries = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) == 2 and ISO.fullmatch(fields[1].lstrip('*')):
            if not re.fullmatch('[a-fA-F0-9]{128}', fields[0]):
                raise ValueError('Invalid SHA512 digest')
            entries.append((fields[1].lstrip('*'), fields[0].lower()))
    if len(entries) != 1:
        raise ValueError('Expected exactly one Debian 13 amd64 netinst ISO in signed manifest')
    return entries[0]


def manifest(directory, refresh=True):
    directory.mkdir(parents=True, exist_ok=True)
    if refresh:
        for name in ('SHA512SUMS', 'SHA512SUMS.sign'):
            fetch(MIRROR+name, directory/name)
    keyring = next((p for p in (Path('/usr/share/keyrings/debian-role-keys.pgp'),
                                Path('/usr/share/keyrings/debian-role-keys.gpg')) if p.is_file()), None)
    if keyring is None:
        raise ValueError('Install the Debian keyring package')
    with tempfile.TemporaryDirectory() as home:
        status = output('gpg', '--batch', '--homedir', home, '--no-default-keyring',
                        '--keyring', keyring, '--status-fd', '1', '--verify',
                        directory/'SHA512SUMS.sign', directory/'SHA512SUMS')
    signer = verified_signer(status)
    name, checksum = manifest_entry((directory/'SHA512SUMS').read_text())
    return {'name': name, 'sha512': checksum, 'signer': signer,
            'url': MIRROR+name}


def obtain_base(info, cache):
    cache.mkdir(parents=True, exist_ok=True)
    base = cache/info['name']
    if base.is_file() and digest(base, 'sha512') == info['sha512']:
        return base
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        downloaded = Path(tmp)/info['name']
        fetch(info['url'], downloaded)
        if digest(downloaded, 'sha512') != info['sha512']:
            raise ValueError('Debian base image SHA512 mismatch')
        downloaded.replace(base)
    return base


def prepare(tag, target):
    sha = resolve(tag)
    run('git', 'worktree', 'add', '--detach', target, sha)
    version = target/VERSION
    expected = tag[1:]
    if version.read_text().strip() != expected:
        # Only the exact historical commits are permitted to have old labels.
        import importlib.util
        spec = importlib.util.spec_from_file_location('milestones', ROOT/'tools/milestones.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if (tag not in module.RETROSPECTIVE or module.RETROSPECTIVE[tag][0] != sha
                or version.read_text().strip() != '0.18'):
            raise ValueError('Tag does not match the reviewed VERSION file')
        version.write_text(expected+'\n')
    return sha


def verify_iso(image, source, tag):
    report = output('xorriso', '-indev', image, '-report_el_torito', 'plain')
    for platform in ('BIOS', 'UEFI'):
        if not re.search(r'El Torito boot img\s*:\s*\d+\s+'+platform+r'\s+y\b', report):
            raise ValueError('Missing bootable '+platform+' entry')
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        paths = ('hlmo/payload.tar', 'hlmo/install-target', 'install.amd/initrd.gz',
                 'install.amd/gtk/initrd.gz', 'md5sum.txt')
        args = ['xorriso', '-osirrox', 'on', '-indev', image]
        for path in paths:
            (tmp/path).parent.mkdir(parents=True, exist_ok=True)
            args.extend(['-extract', '/'+path, str(tmp/path)])
        run(*args)
        if (tmp/'hlmo/install-target').read_bytes() != (source/'config/netinst/install-target').read_bytes():
            raise ValueError('Installer script mismatch')
        with tarfile.open(tmp/'hlmo/payload.tar') as payload:
            version = payload.extractfile('./root/opt/hlmo-tv/VERSION').read().decode().strip()
        if version != tag[1:]:
            raise ValueError('Embedded HLMO TV version mismatch')
        manifest_lines = (tmp/'md5sum.txt').read_text().splitlines()
        for path in paths[:-1]:
            matches = [line.split()[0] for line in manifest_lines
                       if len(line.split()) == 2 and line.split()[1].removeprefix('./') == path]
            if matches != [digest(tmp/path, 'md5')]:
                raise ValueError('Invalid image integrity entry for '+path)
        for path in paths[2:4]:
            import gzip
            with gzip.open(tmp/path, 'rb') as stream:
                preseed = run('cpio', '--quiet', '-i', '--to-stdout', 'preseed.cfg',
                              input=stream.read(), capture=True).stdout
            if preseed != (source/'config/netinst/preseed.cfg').read_bytes():
                raise ValueError('Embedded preseed mismatch')


def filename(tag):
    return 'hlmo-tv-'+validate_tag(tag)[1:]+'-netinst-amd64.iso'


def build(tag, cache, manifest_dir, assets):
    # Verify the same signed manifest used to select the cache key.
    info = manifest(manifest_dir, refresh=False)
    base = obtain_base(info, cache)
    assets.mkdir(parents=True, exist_ok=False)
    image = assets/filename(tag)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp)/'source'
        try:
            sha = prepare(tag, source)
            run('bash', source/'tools/build-netinst', base, image, cwd=source)
            verify_iso(image, source, tag)
            if digest(base, 'sha512') != info['sha512']:
                raise ValueError('Base image changed during build')
            checksum = digest(image)
            metadata = Path(str(image)+'.build-info')
            old = dict(line.split('=', 1) for line in metadata.read_text().splitlines()) if metadata.exists() else {}
            fields = dict(kind='netinst', version=tag[1:], revision=sha,
                          base_name=info['name'], base_url=info['url'],
                          base_sha256=digest(base), base_sha512=info['sha512'],
                          base_signer=info['signer'], iso_sha256=checksum,
                          builder_revision=output('git', 'rev-parse', 'HEAD'))
            if 'input_sha256' in old:
                fields['input_sha256'] = old['input_sha256']
            metadata.write_text(''.join(f'{key}={value}\n' for key, value in fields.items()))
            Path(str(image)+'.sha256').write_text(f'{checksum}  {image.name}\n')
            Path(str(image)+'.build-lock').unlink(missing_ok=True)
        finally:
            if source.exists():
                run('git', 'worktree', 'remove', '--force', source)


def publication_flags(tag):
    if '-rc.' in tag:
        return ['--latest=false', '--prerelease']
    if os.environ.get('HLMO_RELEASE_LATEST') == 'true':
        return ['--latest']
    if os.environ.get('GITHUB_EVENT_NAME') != 'push':
        return ['--latest=false']
    return []


def publish(tag, assets):
    name = filename(tag)
    files = [assets/(name+suffix) for suffix in ('.sha256', '.build-info', '')]
    if set(assets.iterdir()) != set(files) or not all(p.is_file() for p in files):
        raise ValueError('Unexpected release asset set')
    checksum = digest(files[-1])
    if files[0].read_text() != f'{checksum}  {name}\n':
        raise ValueError('Release artifact checksum mismatch')
    metadata = dict(line.split('=', 1) for line in files[1].read_text().splitlines())
    sha = resolve(tag)
    if (metadata.get('revision'), metadata.get('version'), metadata.get('iso_sha256')) != (sha, tag[1:], checksum):
        raise ValueError('Release metadata mismatch')
    # Recheck the live tag rather than relying solely on checkout's local refs.
    remote = output('git', 'ls-remote', 'origin', 'refs/tags/'+tag, 'refs/tags/'+tag+'^{}')
    refs = dict(line.split()[::-1] for line in remote.splitlines())
    if refs.get('refs/tags/'+tag+'^{}', refs.get('refs/tags/'+tag)) != sha:
        raise ValueError('Remote tag changed since checkout')
    found = subprocess.run(['gh', 'release', 'view', tag, '--json', 'assets,isDraft'],
                           text=True, capture_output=True)
    if found.returncode:
        # Create only against the verified existing Git tag. gh creates a draft
        # while uploading the assets, then publishes after successful upload.
        if 'release not found' not in found.stderr.lower():
            raise RuntimeError(found.stderr)
        run('gh', 'release', 'create', tag, '--verify-tag', '--title', tag,
            '--notes', 'Verified HLMO TV netinstall source-tag build. See build-info and SHA256 assets.',
            *publication_flags(tag), *files)
        return
    release = json.loads(found.stdout)
    existing = {asset['name'] for asset in release['assets']}
    if existing.intersection(p.name for p in files):
        raise ValueError('Release assets already exist; refusing to overwrite or mix builds')
    # Preserve release title, notes, draft/pre-release state and existing assets.
    for asset in files:  # Publish the ISO last; never use --clobber.
        run('gh', 'release', 'upload', tag, asset)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['manifest', 'build', 'publish'])
    parser.add_argument('--tag')
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--manifest-dir', type=Path)
    parser.add_argument('--assets', type=Path)
    args = parser.parse_args()
    if args.action == 'manifest':
        print(manifest(args.manifest_dir)['sha512'])
    elif args.action == 'build':
        build(args.tag, args.cache.resolve(), args.manifest_dir.resolve(), args.assets.resolve())
    else:
        publish(args.tag, args.assets.resolve())


if __name__ == '__main__':
    main()
