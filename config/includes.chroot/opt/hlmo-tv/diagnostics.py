# SPDX-License-Identifier: GPL-3.0-or-later
"""Probe the same decoder stack and private cache used by Cog."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from media_probe import SAMPLES, HFR_SAMPLES, HFR_CAPS

POLICY = Path('/opt/hlmo-tv/extensions/feedback/media.json')


def gpu_devices():
    devices = []
    for node in sorted(Path('/sys/class/drm').glob('renderD*')):
        try:
            driver = (node / 'device/driver').resolve(strict=True).name
            vendor = (node / 'device/vendor').read_text().strip()
        except OSError:
            continue
        name = {'0x8086': 'Intel', '0x1002': 'AMD', '0x10de': 'NVIDIA'}.get(vendor, vendor)
        devices.append(f'{name} · {driver} · {node.name}')
    return devices


def probe(env, credentials):
    allowed = {p.stem for p in SAMPLES.glob('*.mkv')}
    profiles = {}
    hfr_decoders = {}
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('media_probe.py'))],
                                **credentials, env=env, capture_output=True, timeout=30)
        output = result.stdout
        complete = result.returncode == 0
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b''
        complete = False
    except OSError:
        output = b''
        complete = False
    for line in output.splitlines():
        try:
            item = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(item, list) or not all(isinstance(s, str) for s in item):
            continue
        if len(item) == 2 and item[0] in allowed and re.fullmatch(r'[a-zA-Z0-9_]+', item[1]):
            profiles[item[0]] = item[1]
        elif (len(item) == 3 and item[0] == 'hfr' and item[1] in HFR_SAMPLES and
              HFR_SAMPLES[item[1]].is_file() and re.fullmatch(r'[a-zA-Z0-9_]+', item[2])):
            hfr_decoders[item[1]] = item[2]
    hfr = {profile:HFR_CAPS.copy() for profile, decoder in hfr_decoders.items()
           if profiles.get(profile) == decoder}
    return dict(devices=gpu_devices(), profiles=profiles, hfr=hfr, complete=complete)


def configure(env, credentials):
    # These defaults allow older Intel and third-party VA drivers to register.
    # Hardware preference still requires a frame from an explicit decoder.
    env.setdefault('GST_VA_ALL_DRIVERS', '1')
    env.setdefault('GST_VAAPI_ALL_DRIVERS', '1')
    report = probe(env, credentials)
    if any(name.startswith('vaapi') for name in report['profiles'].values()):
        env.setdefault('WEBKIT_GST_ENABLE_LEGACY_VAAPI', '1')
    ranks = ['hlsdemux2:0', 'hlsdemux:300']
    ranks.extend(name + ':320' for name in sorted(set(report['profiles'].values())))
    # GStreamer processes these in order, so explicit administrator ranks win.
    ranks.append(env.get('GST_PLUGIN_FEATURE_RANK', ''))
    env['GST_PLUGIN_FEATURE_RANK'] = ','.join(r for r in ranks if r)
    print('Hardware playback:', json.dumps(report), flush=True)
    return report


def publish(report, jellyfin):
    url = urlsplit(jellyfin)
    data = dict(profiles=sorted(report['profiles']), jellyfin=f'{url.scheme}://{url.netloc}' if url.netloc else '',
                hfr={} if os.environ.get('HLMO_YOUTUBE_HFR_NATIVE') == '1' else report.get('hfr', {}),
                youtubeResolutionBoost=os.environ.get('HLMO_YOUTUBE_NATIVE_RESOLUTION') != '1')
    with tempfile.NamedTemporaryFile(dir=POLICY.parent, mode='w', delete=False) as tmp:
        try:
            json.dump(data, tmp)
            tmp.flush()
            os.fchmod(tmp.fileno(), 0o644)
            os.replace(tmp.name, POLICY)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
