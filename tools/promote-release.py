#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan or prepare a stable release from a reviewed release candidate."""
import argparse
from datetime import date
from pathlib import Path
import re

VERSION = Path('config/includes.chroot/opt/hlmo-tv/VERSION')
CHANGELOG = Path('CHANGELOG.md')
SEMVER = re.compile(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-rc\.([1-9]\d*))?')


def read_version(root):
    version = (root / VERSION).read_text().strip()
    match = SEMVER.fullmatch(version)
    if not match:
        raise ValueError(f'Unsupported release version: {version}')
    lines = (root / CHANGELOG).read_text().splitlines(keepends=True)
    if not lines or not re.fullmatch(r'# v'+re.escape(version)+r'(?: \(\d{4}-\d{2}-\d{2}\))?\s*', lines[0]):
        raise ValueError('VERSION and top changelog heading must match')
    return version, match, lines


def plan(root, previous='', allow_stable=False):
    version, match, _ = read_version(root)
    stable = '.'.join(match.groups()[:3])
    if match.group(4):
        return 'v'+stable, 'candidate'
    # A protected-main fallback can merge the version-only promotion as a PR.
    # Only a matching RC -> stable transition qualifies for automatic tagging.
    old = SEMVER.fullmatch(previous.strip())
    if allow_stable or (old and old.group(4) and '.'.join(old.groups()[:3]) == version):
        return 'v'+version, 'stable'
    return '', ''


def promote(root, today=None):
    version, match, lines = read_version(root)
    if not match.group(4):
        raise ValueError('Only a release candidate can be promoted')
    stable = '.'.join(match.groups()[:3])
    heading = '# v'+stable+' ('+(today or date.today()).isoformat()+')\n'
    # Keep the candidate's notes, not a second duplicate entry.
    (root / CHANGELOG).write_text(heading+''.join(lines[1:]))
    (root / VERSION).write_text(stable+'\n')
    return 'v'+stable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('plan','promote'))
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--previous', default='')
    parser.add_argument('--allow-stable', action='store_true', help='Explicitly retry tagging a reviewed stable version')
    args = parser.parse_args()
    try:
        if args.action == 'plan':
            tag, kind = plan(args.root, args.previous, args.allow_stable)
            if tag:
                print(tag, kind)
        else:
            print(promote(args.root))
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
