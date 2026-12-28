# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only inventory and stable identity checks for the installation target."""
import json
import os
from pathlib import Path
import stat
import subprocess

MIN_BYTES = 16 * 1024**3
FIELDS = 'NAME,PATH,TYPE,SIZE,MODEL,VENDOR,SERIAL,RO,MOUNTPOINTS,MAJ:MIN'


def lsblk():
    return json.loads(subprocess.check_output(
        ['lsblk', '--json', '--bytes', '--output', FIELDS],
        text=True, timeout=10))['blockdevices']


def descendants(node):
    yield node
    for child in node.get('children', []):
        yield from descendants(child)


def clean(value):
    return ' '.join(str(value or '').split())


def inventory(nodes=None, sysroot=Path('/sys'), stat_node=os.stat, swaps=Path('/proc/swaps')):
    """Exclude any mounted, read-only, swap, or active stacked disk."""
    if nodes is None:
        nodes = lsblk()
    active_swap = {line.split()[0] for line in swaps.read_text().splitlines()[1:] if line.split()}
    found = []
    for disk in nodes:
        if disk['type'] != 'disk' or disk['ro'] or int(disk['size'] or 0) < MIN_BYTES:
            continue
        path, name = disk['path'], disk['name']
        if not path or path != '/dev/' + name or '/' in name:
            continue
        try:
            if any(
                n['ro'] or any(p for p in (n.get('mountpoints') or []))
                or n['path'] in active_swap
                or n['type'] not in ('disk', 'part')
                or any((sysroot/'class/block'/n['name']/'holders').iterdir())
                for n in descendants(disk)
            ):
                continue
            if (sysroot/'class/block'/name/'device'/'type').exists():
                if (sysroot/'class/block'/name/'device'/'type').read_text().strip() == '5':
                    continue  # optical media
            st = stat_node(path)
            if not stat.S_ISBLK(st.st_mode) or f'{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}' != disk['maj:min']:
                continue
            seq = (sysroot/'class/block'/name/'diskseq').read_text().strip()
            if not seq.isdecimal():
                continue
        except (OSError, ValueError, KeyError):
            continue  # fail closed for devices that disappear
        vendor, model = clean(disk.get('vendor')).rstrip(','), clean(disk.get('model'))
        label = ' '.join(x for x in (vendor if not model.casefold().startswith(vendor.casefold()) else '', model) if x)
        found.append(dict(path=path, name=name, label=label or 'Storage drive',
                          size=int(disk['size']), serial=clean(disk.get('serial')),
                          sequence=seq, major_minor=disk['maj:min']))
    return found


def verify(selected, inventory_fn=inventory):
    match = next((d for d in inventory_fn() if d['path'] == selected['path']), None)
    if match is None or match != selected:
        raise RuntimeError('The selected disk changed or is now in use. No new disk operation was started.')
    return match


def partition_path(disk, number):
    separator = 'p' if disk[-1].isdigit() else ''
    return f'{disk}{separator}{number}'


def layout(uefi):
    # Explicit GPT partition type GUIDs. The separate boot area is never
    # formatted as a normal filesystem in BIOS mode.
    boot = ('size=512MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B'
            if uefi else 'size=2MiB, type=21686148-6449-6E6F-744E-656564454649')
    return ('label: gpt\nunit: sectors\n\n' + boot +
            '\ntype=0FC63DAF-8483-4772-8E79-3D69D8477DE4\n')
