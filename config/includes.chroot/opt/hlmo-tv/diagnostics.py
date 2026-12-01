# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess
from pathlib import Path

def graphics():
    for path in sorted(Path('/sys/class/drm').glob('card[0-9]*')):
        if '-' not in path.name:
            print('DRM',path.name,'driver',(path/'device/driver').resolve().name,flush=True)
    for plugin in ('va','vaapi','nvcodec','libav','hls'):
        try:
            found=subprocess.run(['gst-inspect-1.0',plugin],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=4).returncode==0
        except (OSError,subprocess.TimeoutExpired):found=False
        print('GStreamer plugin',plugin,'available' if found else 'unavailable',flush=True)
