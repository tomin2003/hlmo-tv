# SPDX-License-Identifier: GPL-3.0-or-later
"""Run only as the browser account. Verify codec output and bounded HFR decoding."""
from pathlib import Path
import json
import os
import time

SAMPLES = Path(__file__).with_name('media-samples')
FORMATS = {
    'h264': ('video/x-h264', 'h264parse'),
    'hevc': ('video/x-h265', 'h265parse'),
    'vp8': ('video/x-vp8', ''),
    'vp9': ('video/x-vp9', 'vp9parse'),
    'av1': ('video/x-av1', 'av1parse'),
    'mpeg2': ('video/mpeg,mpegversion=(int)2', 'mpegvideoparse'),
}
HFR_SAMPLES = {profile: SAMPLES/'hfr'/f'{profile}-1080p60.mkv'
               for profile in ('h264-main', 'h264-high')}
HFR_CAPS = dict(width=1920, height=1080, framerate=60, bitrate=8000000)


def outputs_frame(Gst, sample, parser, factory, *, frames=1, seconds=None):
    pipeline = None
    try:
        # Only the demuxer chooses a pad dynamically. The decoder is explicit.
        chain = ['filesrc name=source', 'matroskademux', parser, factory,
                 'fakesink name=sink sync=false enable-last-sample=true']
        pipeline = Gst.parse_launch(' ! '.join(part for part in chain if part))
        pipeline.get_by_name('source').set_property('location', str(sample))
        started = time.monotonic()
        pipeline.set_state(Gst.State.PLAYING)
        message = pipeline.get_bus().timed_pop_filtered(
            2 * Gst.SECOND, Gst.MessageType.ERROR | Gst.MessageType.EOS)
        elapsed = time.monotonic() - started
        sink = pipeline.get_by_name('sink')
        if not (message and message.type == Gst.MessageType.EOS and sink.get_property('last-sample')):
            return False
        if frames == 1 and seconds is None:
            return True
        # GstBaseSink counts actual decoded buffers, not encoded packets.
        # Unsynchronised decoding must complete at least real-time, including
        # pipeline startup. This is a conservative synthetic test, not a
        # guarantee of smooth presentation through WebKit and the display.
        stats = sink.get_property('stats')
        return (int(stats.get_value('rendered')) == frames and
                int(stats.get_value('dropped')) == 0 and
                (seconds is None or elapsed <= seconds))
    except Exception:
        return False
    finally:
        if pipeline:
            pipeline.set_state(Gst.State.NULL)


def main():
    import gi
    gi.require_version('Gst', '1.0')
    from gi.repository import Gst
    Gst.init(None)
    disabled = {pair.split(':')[0] for pair in os.environ.get('GST_PLUGIN_FEATURE_RANK', '').split(',')
                if pair.lower().endswith((':0', ':none'))}
    factories = Gst.Registry.get().get_feature_list(Gst.ElementFactory)
    tested = {}
    for family, (mime, parser) in FORMATS.items():
        caps = Gst.Caps.from_string(mime)
        candidates = [f for f in factories
                      if 'Decoder' in (f.get_metadata('klass') or '')
                      and ('Hardware' in f.get_metadata('klass') or
                           f.get_plugin_name() in ('va', 'vaapi', 'nvcodec', 'v4l2codecs', 'vulkan'))
                      and f.get_name() not in disabled
                      and not (f.get_plugin_name() == 'vaapi' and
                               os.environ.get('WEBKIT_GST_ENABLE_LEGACY_VAAPI') == '0')
                      and f.can_sink_any_caps(caps)]
        for sample in sorted(SAMPLES.glob(family + '*.mkv')):
            for factory in sorted(candidates, key=lambda f: (-f.get_rank(), f.get_name())):
                if outputs_frame(Gst, sample, parser, factory.get_name()):
                    tested[sample.stem] = factory.get_name()
                    print(json.dumps([sample.stem, tested[sample.stem]]), flush=True)
                    break
    # Keep these separate from the small per-profile samples. Only test the
    # same decoder already selected for the exact AVC profile.
    for profile, sample in HFR_SAMPLES.items():
        factory = tested.get(profile)
        if factory and sample.is_file() and outputs_frame(
                Gst, sample, FORMATS['h264'][1], factory,
                frames=HFR_CAPS['framerate'], seconds=1):
            print(json.dumps(['hfr', profile, factory]), flush=True)


if __name__ == '__main__':
    main()
