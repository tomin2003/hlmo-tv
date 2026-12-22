# SPDX-License-Identifier: GPL-3.0-or-later
"""List historical release targets or prepare a versioned worktree in a full clone."""
import argparse
from pathlib import Path
import subprocess

VERSION = 'config/includes.chroot/opt/hlmo-tv/VERSION'
EXISTING = {
    'v0.17': ('d81b4addd3fe6fbaf78c1a04d7ae866455504e13', 'Initial Git release'),
    'v0.18': ('792c461a48524fd5a6c2a9d9fb84be17a7411436', 'Media negotiation and netinstall'),
}
RETROSPECTIVE = {
    'v0.18.1': ('332e704f1d91363b128c1b5fda6d41f2801ac0f1', 'Netinstall, Unicode SSID and Bluetooth stability fixes'),
    'v0.19.0': ('fc12baea87f7f4a949267f27d8fa0620b18be9af', 'Address editor, indicators, pairing isolation and ISO builds'),
    'v0.20.0': ('1ccbb4cde2160797565957361c124250575ac261', 'Themes, Theme Studio, hints and navigation audio'),
    'v0.21.0-rc.1': ('637e9fa926f5a8d51a804140576bf43e3a7989b1', 'Software standby, power overlays, protection and SSH deployment'),
    'v0.21.0': ('830cee378b1770ec769b74682fd1071327596ec2', 'Display power control, pixel-perfect orbit and Jellyfin contrast'),
}
ALL = {**EXISTING, **RETROSPECTIVE}

def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', choices=ALL, nargs='?')
    parser.add_argument('directory', type=Path, nargs='?')
    args = parser.parse_args()
    root = Path(git('rev-parse', '--show-toplevel')).resolve()
    tags = set(git('tag', '--list').splitlines())
    previous = None
    for name, (sha, description) in ALL.items():
        if previous:
            git('merge-base', '--is-ancestor', previous, sha)
        previous = sha
        if name in tags and git('rev-parse', 'refs/tags/'+name+'^{commit}') != sha:
            raise SystemExit('Conflicting tag '+name)
        source = git('show', sha+':'+VERSION)
        if source != ('0.17' if name == 'v0.17' else '0.18'):
            raise SystemExit('Unexpected VERSION at '+sha)
        print(name, sha[:7], 'tagged' if name in tags else 'untagged', description)
    if bool(args.version) != bool(args.directory):
        parser.error('specify both version and destination')
    if not args.version:
        return
    name = args.version
    sha, description = ALL[name]
    target = args.directory.resolve()
    if target == root or root in target.parents or target.exists():
        raise SystemExit('Choose a new directory outside the checkout.')
    git('worktree', 'add', '--detach', str(target), sha)
    path = target / VERSION
    if path.is_symlink() or not path.is_file() or target not in path.resolve().parents:
        raise SystemExit('Unexpected VERSION path')
    if name in RETROSPECTIVE:
        path.write_text(name[1:]+'\n', encoding='ascii')
    print('Build directory:', target, 'System version:', path.read_text().strip())

if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError:
        raise SystemExit('Git failed. Check clone depth, tag conflicts and Git diagnostics above.')
